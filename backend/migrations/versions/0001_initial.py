"""Initial schema."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE sessions (
    id uuid PRIMARY KEY,
    token_hash bytea NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE collections (
    id uuid PRIMARY KEY,
    session_id uuid REFERENCES sessions(id) ON DELETE CASCADE,
    is_demo boolean NOT NULL DEFAULT false,
    name text NOT NULL,
    description text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (is_demo = (session_id IS NULL))
);
CREATE INDEX ON collections (session_id);

CREATE TABLE documents (
    id uuid PRIMARY KEY,
    collection_id uuid NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    title text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, collection_id)
);
CREATE INDEX ON documents (collection_id);

CREATE TABLE index_configs (
    id text PRIMARY KEY,
    settings jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE versions (
    id uuid PRIMARY KEY,
    document_id uuid NOT NULL,
    collection_id uuid NOT NULL,
    number integer NOT NULL CHECK (number > 0),
    label text,
    filename text NOT NULL,
    media_type text NOT NULL,
    byte_size bigint NOT NULL,
    content_hash char(64) NOT NULL,
    document_date date,
    uploaded_at timestamptz NOT NULL DEFAULT now(),
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'ready', 'failed')),
    error_code text,
    error_message text,
    notes jsonb NOT NULL DEFAULT '[]',
    page_count integer,
    text text,
    pages jsonb,
    index_config_id text REFERENCES index_configs(id),
    indexed_at timestamptz,
    FOREIGN KEY (document_id, collection_id)
        REFERENCES documents (id, collection_id) ON DELETE CASCADE,
    UNIQUE (document_id, number),
    UNIQUE (collection_id, content_hash)
);

CREATE TABLE version_files (
    version_id uuid PRIMARY KEY REFERENCES versions(id) ON DELETE CASCADE,
    data bytea NOT NULL
);

CREATE TABLE chunks (
    id uuid PRIMARY KEY,
    version_id uuid NOT NULL REFERENCES versions(id) ON DELETE CASCADE,
    ordinal integer NOT NULL,
    text text NOT NULL,
    section text,
    char_start integer NOT NULL,
    char_end integer NOT NULL,
    page_index integer,
    page_label text,
    line_start integer,
    line_end integer,
    index_config_id text NOT NULL REFERENCES index_configs(id),
    embedding vector(384) NOT NULL,
    tsv tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(section, '')), 'B')
        || setweight(to_tsvector('english', text), 'A')
    ) STORED,
    UNIQUE (version_id, ordinal)
);
CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv);

CREATE TABLE ingest_jobs (
    id uuid PRIMARY KEY,
    version_id uuid NOT NULL UNIQUE REFERENCES versions(id) ON DELETE CASCADE,
    collection_id uuid NOT NULL,
    session_id uuid,
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'done', 'failed')),
    stage text NOT NULL DEFAULT 'queued',
    attempts integer NOT NULL DEFAULT 0,
    lease_owner text,
    lease_until timestamptz,
    flow_run_id text,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz
);
CREATE INDEX ON ingest_jobs (status, created_at);

CREATE TABLE runs (
    id uuid PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    collection_id uuid REFERENCES collections(id) ON DELETE SET NULL,
    collection_name text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('ask', 'claim', 'change')),
    question text NOT NULL,
    scope jsonb NOT NULL,
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'done', 'failed')),
    outcome text CHECK (outcome IN ('supported', 'conflicting', 'insufficient')),
    interpretation text,
    unresolved text,
    notices jsonb NOT NULL DEFAULT '[]',
    trace jsonb NOT NULL DEFAULT '[]',
    usage jsonb NOT NULL DEFAULT '{}',
    error_code text,
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);
CREATE INDEX ON runs (session_id, created_at DESC);
CREATE INDEX ON runs (created_at);

CREATE TABLE statements (
    id uuid PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    ordinal integer NOT NULL,
    text text NOT NULL,
    unmatched_figures jsonb NOT NULL DEFAULT '[]',
    UNIQUE (run_id, ordinal)
);

-- A citation is anchored to version_id plus offsets into that version's text,
-- so it survives re-indexing. version_id becomes NULL when the source is
-- deleted, and the trigger below removes the copied quotation at that moment.
CREATE TABLE citations (
    id uuid PRIMARY KEY,
    statement_id uuid NOT NULL REFERENCES statements(id) ON DELETE CASCADE,
    ordinal integer NOT NULL,
    chunk_id uuid REFERENCES chunks(id) ON DELETE SET NULL,
    version_id uuid REFERENCES versions(id) ON DELETE SET NULL,
    relation text NOT NULL CHECK (relation IN ('supports', 'conflicts', 'related')),
    quote text,
    quote_start integer,
    quote_end integer,
    document_title text NOT NULL,
    version_number integer NOT NULL,
    version_label text,
    location jsonb NOT NULL,
    was_latest boolean NOT NULL
);
CREATE INDEX ON citations (chunk_id);
CREATE INDEX ON citations (version_id);
CREATE INDEX ON citations (statement_id);

CREATE FUNCTION purge_citation_quote() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.version_id IS NULL THEN
        NEW.quote := NULL;
        NEW.quote_start := NULL;
        NEW.quote_end := NULL;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER citations_purge BEFORE UPDATE ON citations
    FOR EACH ROW EXECUTE FUNCTION purge_citation_quote();

CREATE TABLE operator_settings (
    key text PRIMARY KEY,
    value jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
"""


def upgrade() -> None:
    for statement in _split(SCHEMA):
        op.execute(statement)


def downgrade() -> None:
    op.execute(
        "DROP TABLE operator_settings, citations, statements, runs, ingest_jobs, chunks,"
        " version_files, versions, index_configs, documents, collections, sessions CASCADE"
    )
    op.execute("DROP FUNCTION purge_citation_quote")


def _split(sql: str) -> list[str]:
    out, buf, quoted = [], [], False
    for line in sql.splitlines():
        buf.append(line)
        if line.count("$$") == 1:
            quoted = not quoted
        if line.rstrip().endswith(";") and not quoted:
            out.append("\n".join(buf))
            buf = []
    return [s for s in out if s.strip()]
