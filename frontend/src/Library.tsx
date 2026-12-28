import { useRef, useState, type FormEvent } from "react";
import { api, message, type Collection, type Doc, type Session, type Version } from "./api";
import { day, Modal, Notice, size, versionName } from "./ui";

type Target = { kind: "document" } | { kind: "version"; doc: Doc };
/** Other failures are about the file itself, so repeating them cannot help. */
const RETRYABLE = ["internal", "interrupted", "parse_timeout"];
type Removal = { title: string; detail: string; run: () => Promise<unknown> };

export function Library({ session, collection, collections, docs, refreshDocs, refreshCollections, onSelect, onCompare, onReset }: {
  session: Session; collection: Collection; collections: Collection[]; docs: Doc[];
  refreshDocs: () => Promise<void>; refreshCollections: () => Promise<void>;
  onSelect: (id: string) => void; onCompare: (documentId: string) => void; onReset: () => void;
}) {
  const [upload, setUpload] = useState<Target | null>(null);
  const [creating, setCreating] = useState(false);
  const [removal, setRemoval] = useState<Removal | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const own = collections.filter((c) => !c.is_demo);
  const { limits } = session;

  const retry = async (v: Version) => {
    setError(null);
    try {
      await api.post(`versions/${v.id}/retry`);
      await refreshDocs();
    } catch (e) {
      setError(message(e));
    }
  };

  return (
    <>
      <div className="heading">
        <div>
          <h1>{collection.name}</h1>
          <p>{collection.description}</p>
        </div>
        <div className="actions">
          {!collection.is_demo && (
            <button type="button" className="primary" onClick={() => setUpload({ kind: "document" })}>
              Upload a document
            </button>
          )}
          <button type="button" onClick={() => setCreating(true)} disabled={own.length >= limits.max_collections}>
            New collection
          </button>
        </div>
      </div>
      {collection.is_demo && (
        <Notice>
          This shared demo is read-only and contains invented documents. To use your own files, create a collection.
        </Notice>
      )}
      {notice && <Notice><span role="status">{notice}</span></Notice>}
      {error && <Notice tone="error">{error}</Notice>}

      {docs.length === 0 && (
        <div className="empty">
          <h2>No documents yet</h2>
          <p>Upload a text PDF, Markdown or plain text file of up to {size(limits.max_upload_bytes)}. Then add revised
            versions to the same document to compare them.</p>
        </div>
      )}
      <ul className="documents">
        {docs.map((d) => (
          <li key={d.id}>
            <div className="doc-head">
              <h2>{d.title}</h2>
              <div className="actions">
                {d.versions.filter((v) => v.status === "ready").length > 1 && (
                  <button type="button" onClick={() => onCompare(d.id)}>
                    Compare versions<span className="sr"> of {d.title}</span>
                  </button>
                )}
                {!collection.is_demo && (
                  <>
                    <button type="button" onClick={() => setUpload({ kind: "version", doc: d })}>
                      Add version<span className="sr"> of {d.title}</span>
                    </button>
                    <button type="button" className="danger" onClick={() => setRemoval({
                      title: `Delete “${d.title}”?`,
                      detail: "This removes every version, its file, extracted text and search index. Saved answers that cite it will show that the source is unavailable.",
                      run: () => api.del(`documents/${d.id}`),
                    })}>
                      Delete<span className="sr"> {d.title}</span>
                    </button>
                  </>
                )}
              </div>
            </div>
            <ol className="versions" reversed>
              {d.versions.map((v) => <VersionRow key={v.id} v={v} demo={collection.is_demo} onRetry={() => void retry(v)} />)}
            </ol>
          </li>
        ))}
      </ul>

      <section className="data-note" aria-labelledby="data-heading">
        <h2 id="data-heading">Your data</h2>
        <p>
          Files, extracted text and answers are stored on this server and tied to this browser. They are deleted
          when you delete them, or after {limits.session_days} days without a visit. Clearing your cookies loses access to them.
          Backups made by the operator can hold deleted data for longer.
        </p>
        <p>
          You can store up to {limits.max_files} files or {size(limits.max_session_bytes)}. Do not upload confidential documents to a
          public demo.
        </p>
        <div className="actions">
          {!collection.is_demo && (
            <button type="button" className="danger" onClick={() => setRemoval({
              title: `Delete the collection “${collection.name}”?`,
              detail: "This removes all of its documents, versions and search indexes. Saved answers stay in your history without their sources.",
              run: async () => { await api.del(`collections/${collection.id}`); await refreshCollections(); },
            })}>Delete this collection</button>
          )}
          <button type="button" className="danger" onClick={() => setRemoval({
            title: "Delete all your data?",
            detail: "This removes every collection, document and answer created in this browser. It cannot be undone.",
            run: async () => { await api.del("session"); onReset(); },
          })}>Delete all my data</button>
        </div>
      </section>

      {upload && (
        <UploadForm target={upload} collection={collection} session={session} onClose={() => setUpload(null)}
          onDone={(text) => { setUpload(null); setNotice(text); void refreshDocs(); void refreshCollections(); }} />
      )}
      {creating && (
        <NewCollection onClose={() => setCreating(false)} onDone={async (id) => {
          setCreating(false);
          await refreshCollections();
          onSelect(id);
        }} />
      )}
      {removal && (
        <ConfirmDelete removal={removal} onClose={() => setRemoval(null)}
          onDone={() => { setRemoval(null); setNotice("Deleted."); void refreshDocs().catch(() => undefined); }} />
      )}
    </>
  );
}

function VersionRow({ v, demo, onRetry }: { v: Version; demo: boolean; onRetry: () => void }) {
  const working = v.status === "queued" || v.status === "processing";
  return (
    <li>
      <div>
        <strong>{versionName(v)}</strong>{" "}
        {v.status === "ready" && (v.is_latest ? <span className="tag">Latest</span> : <span className="tag older">Older version</span>)}
        {working && <span className="tag working" role="status">{v.stage === "queued" ? "Waiting to process" : `Processing: ${v.stage}`}</span>}
        {v.status === "failed" && <span className="tag failed">Failed</span>}
      </div>
      <div className="meta">
        {v.document_date ? `Dated ${day(v.document_date)}` : "No document date given"} · Uploaded {day(v.uploaded_at)} ·{" "}
        {v.filename} · {size(v.byte_size)}{v.page_count ? ` · ${v.page_count} pages` : ""}
      </div>
      {v.error_message && (
        <Notice tone={v.status === "failed" ? "error" : "warn"}>
          {v.error_message}{" "}
          {v.status === "failed" && !demo && RETRYABLE.includes(v.error_code ?? "") && <button type="button" onClick={onRetry}>Retry</button>}
        </Notice>
      )}
      {v.notes.map((n) => <Notice key={n} tone="warn">{n}</Notice>)}
    </li>
  );
}

function UploadForm({ target, collection, session, onClose, onDone }: {
  target: Target; collection: Collection; session: Session; onClose: () => void; onDone: (text: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const isVersion = target.kind === "version";
  const limit = session.limits.max_upload_bytes;

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = file.current?.files?.[0];
    if (!f) return setError("Choose a file first.");
    if (f.size > limit) return setError(`This file is ${size(f.size)}. The limit is ${size(limit)}.`);
    setBusy(true);
    setError(null);
    try {
      const path = isVersion ? `documents/${target.doc.id}/versions` : `collections/${collection.id}/documents`;
      const r = await api.post<{ duplicate: boolean; title: string; number: number }>(path, new FormData(e.currentTarget));
      onDone(r.duplicate
        ? `This file is already in the collection as “${r.title}”, version ${r.number}. Nothing was added.`
        : `Uploaded “${r.title}”, version ${r.number}. It can be searched once processing finishes.`);
    } catch (err) {
      setError(message(err));
      setBusy(false);
    }
  };

  return (
    <Modal title={isVersion ? `Add a version of “${target.doc.title}”` : "Upload a document"} onClose={onClose}>
      <form onSubmit={submit} className="stack">
        <label>
          File
          <input ref={file} type="file" name="file" accept=".pdf,.md,.markdown,.txt" required />
          <small>Text PDF, Markdown or plain text, up to {size(limit)} and {session.limits.max_pages} pages. Scanned PDFs are not supported.</small>
        </label>
        {!isVersion && <label>Title <small>Optional. The file name is used if empty.</small><input name="title" maxLength={200} /></label>}
        <label>Version label <small>Optional, for example “2.0” or “March 2026”.</small><input name="label" maxLength={80} /></label>
        <label>Document date <small>Optional. The date on the document, not today’s date.</small><input name="document_date" type="date" /></label>
        {error && <Notice tone="error">{error}</Notice>}
        <div className="actions">
          <button type="submit" className="primary" disabled={busy}>{busy ? "Uploading…" : "Upload"}</button>
          <button type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Modal>
  );
}

function NewCollection({ onClose, onDone }: { onClose: () => void; onDone: (id: string) => Promise<void> }) {
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await onDone((await api.post<Collection>("collections", { name })).id);
    } catch (err) {
      setError(message(err));
    }
  };
  return (
    <Modal title="New collection" onClose={onClose}>
      <form onSubmit={submit} className="stack">
        <label>Name<input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} required autoFocus /></label>
        {error && <Notice tone="error">{error}</Notice>}
        <div className="actions">
          <button type="submit" className="primary">Create collection</button>
          <button type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Modal>
  );
}

function ConfirmDelete({ removal, onClose, onDone }: { removal: Removal; onClose: () => void; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const run = () => removal.run().then(onDone, (e) => setError(message(e)));
  return (
    <Modal title={removal.title} onClose={onClose}>
      <p>{removal.detail}</p>
      {error && <Notice tone="error">{error}</Notice>}
      <div className="actions">
        <button type="button" className="danger solid" onClick={() => void run()}>Delete</button>
        <button type="button" onClick={onClose}>Keep</button>
      </div>
    </Modal>
  );
}
