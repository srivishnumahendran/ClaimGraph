import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, message, type Collection, type Doc, type Run, type RunSummary, type SearchHit, type Session } from "./api";
import type { Draft } from "./App";
import { RunResult } from "./RunResult";
import type { SourceRef } from "./SourceViewer";
import { day, Notice, OlderTag, readyVersions, ScopePicker, versionName } from "./ui";

const COPY = {
  ask: {
    title: "Ask the documents", label: "Your question", button: "Investigate",
    placeholder: "For example: How long do annual customers have to request a refund?",
    examples: ["How long do annual customers have to request a refund?", "What does the Team plan cost?",
      "What is the API rate limit?"],
  },
  claim: {
    title: "Check a claim", label: "Claim to check", button: "Check this claim",
    placeholder: "For example: The Team plan allows files of up to 25 GB.",
    examples: ["The Team plan allows files of up to 25 GB.", "Deleted files stay in the bin for 14 days.",
      "The service guarantees 99.95% availability."],
  },
};

export function Disclosure({ session }: { session: Session }) {
  const { ai } = session;
  if (!ai.available) return <Notice tone="warn">{ai.reason}</Notice>;
  return (
    <p className="disclosure">
      {ai.is_local
        ? `Your text and the passages found are processed by ${ai.model} on this server.`
        : `Your text, the titles of the selected documents and the passages found are sent to ${ai.provider}, model ${ai.model}. Whole files are not sent.`}{" "}
      {session.runs_remaining} of {session.limits.runs_per_day} investigations left today.
    </p>
  );
}

export function Investigate({ kind, session, collection, docs, runId, draft, onDraft, onSource, onRun, onFinished }: {
  kind: "ask" | "claim"; session: Session; collection: Collection; docs: Doc[]; runId: string | null;
  draft: Draft; onDraft: (d: Draft) => void; onSource: (s: SourceRef) => void;
  onRun: (id: string | null) => void; onFinished: () => void;
}) {
  const copy = COPY[kind];
  const [run, setRun] = useState<Run | null>(null);
  const [history, setHistory] = useState<RunSummary[]>([]);
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ready = readyVersions(docs).length > 0;
  const result = useRef<HTMLElement>(null);
  /** On narrow screens the result sits below the form. */
  const showResult = () => {
    if (matchMedia("(max-width: 860px)").matches) requestAnimationFrame(() => { void result.current?.scrollIntoView(); });
  };

  const loadHistory = useCallback(
    () => api.get<RunSummary[]>(`runs?collection_id=${collection.id}`).then(setHistory, () => undefined), [collection.id]);
  useEffect(() => { void loadHistory(); }, [loadHistory]);

  useEffect(() => {
    if (!runId) return setRun(null);
    let stopped = false;
    let timer = 0;
    const poll = async () => {
      try {
        const r = await api.get<Run>(`runs/${runId}`);
        if (stopped) return;
        setRun(r);
        if (r.status === "queued" || r.status === "running") timer = window.setTimeout(poll, 900);
        else { void loadHistory(); onFinished(); }
      } catch (e) {
        if (!stopped) setError(message(e));
      }
    };
    setHits(null);
    void poll();
    return () => { stopped = true; clearTimeout(timer); };
  }, [runId]);

  const guard = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try { await work(); } catch (e) { setError(message(e)); }
    setBusy(false);
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void guard(async () => onRun((await api.post<{ id: string }>("runs", {
      collection_id: collection.id, kind, question: draft.question, scope: draft.scope,
    })).id)).then(showResult);
  };
  const searchOnly = () => guard(async () => {
    const found = await api.post<SearchHit[]>(`collections/${collection.id}/search`, { query: draft.question, scope: draft.scope });
    onRun(null);
    setHits(found);
  }).then(showResult);
  const active = run?.status === "queued" || run?.status === "running";
  const empty = !draft.question.trim() || (draft.scope.mode === "versions" && draft.scope.version_ids.length === 0);
  const mine = history.filter((h) => (kind === "claim") === (h.kind === "claim"));

  return (
    <div className="workspace">
      <section aria-labelledby="ask-title">
        <h1 id="ask-title">{copy.title}</h1>
        {!ready && <Notice>No document in this collection is ready to search yet. Add or finish processing one in the Library.</Notice>}
        <form onSubmit={submit} className="stack">
          <label htmlFor="question">{copy.label}</label>
          <textarea id="question" rows={3} maxLength={1000} value={draft.question} placeholder={copy.placeholder}
            onChange={(e) => onDraft({ ...draft, question: e.target.value })} />
          {collection.is_demo && !draft.question && (
            <div className="examples">
              Try:{" "}
              {copy.examples.map((x) => (
                <button type="button" className="link" key={x} onClick={() => onDraft({ ...draft, question: x })}>{x}</button>
              ))}
            </div>
          )}
          <ScopePicker docs={docs} scope={draft.scope} onChange={(scope) => onDraft({ ...draft, scope })} />
          <Disclosure session={session} />
          {error && <Notice tone="error">{error}</Notice>}
          <div className="actions">
            <button type="submit" className="primary"
              disabled={busy || active || empty || !ready || !session.ai.available || session.runs_remaining === 0}>
              {active ? "Investigating…" : copy.button}
            </button>
            <button type="button" onClick={() => void searchOnly()} disabled={busy || empty || !ready}>
              Search passages only
            </button>
          </div>
        </form>
        {mine.length > 0 && (
          <div className="history">
            <h2>Earlier in this collection</h2>
            <ul>
              {mine.slice(0, 8).map((h) => (
                <li key={h.id}>
                  <button type="button" className="link" aria-current={h.id === runId ? "true" : undefined} onClick={() => onRun(h.id)}>
                    {h.question}
                  </button>
                  <small>{h.status === "failed" ? "Did not finish" : (h.outcome ?? "running")}, {day(h.created_at)}</small>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>
      <section className="result" aria-label="Result" ref={result}>
        {hits ? <Hits hits={hits} onSource={onSource} />
          : run ? (
            <RunResult run={run} onSource={onSource} onDeleted={() => { onRun(null); void loadHistory(); }} />
          ) : (
            <div className="empty">
              <h2>{kind === "ask" ? "Answers appear here with their sources" : "The evidence for and against appears here"}</h2>
              <p>Every statement links to an exact passage. When the documents do not settle the point, the result says so.</p>
            </div>
          )}
      </section>
    </div>
  );
}

function Hits({ hits, onSource }: { hits: SearchHit[]; onSource: (s: SourceRef) => void }) {
  return (
    <>
      <h2>Passages found</h2>
      <p className="meta">Combined keyword and meaning search. No AI model wrote or judged these results.</p>
      {hits.length === 0 && <p>No passages matched. Try different words or include more versions.</p>}
      <ul className="slips">
        {hits.map((h) => (
          <li key={h.id} className="slip related">
            <blockquote>{h.text}</blockquote>
            <p className="meta">
              {h.document_title}, {versionName({ number: h.version_number, label: h.version_label })}, {h.location.text}{" "}
              <OlderTag latest={h.is_latest} />
            </p>
            <button type="button" className="link" onClick={() => onSource({ version_id: h.version_id, start: h.char_start, end: h.char_end })}>
              Open in context
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

