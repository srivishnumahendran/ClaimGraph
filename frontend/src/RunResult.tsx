import { useState } from "react";
import { api, message, type Citation, type Run, type TraceStep } from "./api";
import type { SourceRef } from "./SourceViewer";
import { Notice, OlderTag, OUTCOMES, OutcomeBadge, RELATIONS, versionName } from "./ui";

const ACTIONS: Record<string, string> = {
  search_passages: "Searched passages", read_passage: "Read a passage in context",
  compare_versions: "Compared versions", "verify citations": "Checked citations",
  "choose next action": "Model chose the next action", limits: "Stopped at a limit",
};

export function RunResult({ run, onSource, onDeleted }: {
  run: Run; onSource: (s: SourceRef) => void; onDeleted?: () => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const active = run.status === "queued" || run.status === "running";
  const last = run.trace.at(-1);
  const relations = run.statements.flatMap((s) => s.citations.map((c) => c.relation));
  const count = (r: string) => relations.filter((x) => x === r).length;
  return (
    <article className="run">
      <p className="asked">{run.question}</p>
      {active && (
        <p role="status" className="loading">
          {last ? `${ACTIONS[last.name] ?? last.name}. ` : ""}
          {run.status === "queued" ? "Waiting to start…" : "Investigating the selected sources…"}
        </p>
      )}
      {run.status === "failed" && (
        <Notice tone="error">
          {run.error} {run.trace.some((t) => t.evidence.length > 0) && "The passages found before it stopped are listed below."}
        </Notice>
      )}
      {run.status === "done" && run.outcome && (
        <>
          <OutcomeBadge outcome={run.outcome} />
          {run.kind === "claim" && relations.length > 0 && (
            <p className="tally">{count("supports")} supporting, {count("conflicts")} conflicting, {count("related")} related</p>
          )}
          <p className="meta">{OUTCOMES[run.outcome].note}</p>
          {run.notices.map((n) => <Notice key={n} tone="warn">{n}</Notice>)}
          {run.statements.length > 0 && <h2>What the sources say</h2>}
          <ol className="statements">
            {run.statements.map((s) => (
              <li key={s.id}>
                <p className="statement">{s.text}</p>
                {s.unmatched_figures.length > 0 && (
                  <Notice tone="warn">
                    Check this statement: {s.unmatched_figures.join(", ")} does not appear in the cited passages.
                  </Notice>
                )}
                <ul className="slips">
                  {s.citations.map((c) => <Slip key={c.id} c={c} onSource={onSource} />)}
                </ul>
              </li>
            ))}
          </ol>
          {run.interpretation && (
            <section className="interpretation">
              <h2>The model’s interpretation</h2>
              <p>{run.interpretation}</p>
              <small>Written by the model. This is not a statement from a source.</small>
            </section>
          )}
          {run.unresolved && <section><h2>Unresolved</h2><p>{run.unresolved}</p></section>}
        </>
      )}
      {run.trace.length > 0 && <Trace run={run} onSource={onSource} />}
      {!active && (
        <div className="actions">
          {run.status === "done" && <a className="button" href={`api/runs/${run.id}/export`} download>Export as Markdown</a>}
          {onDeleted && (
            <button type="button" className="danger" onClick={() => api.del(`runs/${run.id}`).then(onDeleted, (e) => setError(message(e)))}>
              Delete this answer
            </button>
          )}
        </div>
      )}
      {error && <Notice tone="error">{error}</Notice>}
    </article>
  );
}

function Slip({ c, onSource }: { c: Citation; onSource: (s: SourceRef) => void }) {
  return (
    <li className={`slip ${c.relation}`}>
      <span className="relation"><span className="n">{c.n}</span> {RELATIONS[c.relation]}</span>
      {c.available ? <blockquote>{c.quote}</blockquote> : <p className="gone">Source unavailable. The document was deleted.</p>}
      <p className="meta">
        {c.document_title}, {versionName({ number: c.version_number, label: c.version_label })}, {c.location.text}{" "}
        <OlderTag latest={c.is_latest} />
      </p>
      {c.available && (
        <button type="button" className="link"
          onClick={() => onSource({ version_id: c.version_id!, start: c.quote_start!, end: c.quote_end! })}>
          Open in context<span className="sr"> (citation {c.n})</span>
        </button>
      )}
    </li>
  );
}

function Trace({ run, onSource }: { run: Run; onSource: (s: SourceRef) => void }) {
  const u = run.usage;
  const input = (u.input_tokens ?? 0) + (u.cache_read_tokens ?? 0) + (u.cache_write_tokens ?? 0);
  return (
    <details className="trace" open={run.status !== "done"}>
      <summary>Investigation steps ({run.trace.filter((t) => t.kind === "tool").length} tool calls)</summary>
      <ol>
        {run.trace.map((t) => (
          <li key={t.step} className={t.outcome === "ok" ? "" : "problem"}>
            <div>
              <strong>{ACTIONS[t.name] ?? t.name}</strong>
              {describe(t) && <span> {describe(t)}</span>}
              <small> {(t.ms / 1000).toFixed(1)} s{t.outcome !== "ok" ? `, ${t.outcome}` : ""}</small>
            </div>
            {t.detail && t.kind !== "tool" && <p className="meta">{t.detail}</p>}
            {t.detail && t.kind === "tool" && t.outcome !== "ok" && <p className="meta">{t.detail}</p>}
            {t.evidence.length > 0 && t.kind === "tool" && (
              <ul>
                {t.evidence.map((e) => (
                  <li key={e.alias}><button type="button" className="link" onClick={() => onSource(e)}>{e.alias}: {e.source}</button></li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ol>
      <p className="meta">
        {u.models?.join(", ") || "No model reply"} · {u.model_calls ?? 0} model calls · {input.toLocaleString()} input and{" "}
        {(u.output_tokens ?? 0).toLocaleString()} output tokens · {u.seconds ?? 0} s
      </p>
    </details>
  );
}

function describe(t: TraceStep): string {
  if (t.name === "search_passages") return `for “${t.args.query}” (${t.args.mode})`;
  if (t.name === "read_passage") return `${t.args.passage ?? ""}`;
  if (t.name === "compare_versions") return `${t.args.from_version} and ${t.args.to_version}`;
  return "";
}
