import { useEffect, useState } from "react";
import { api, message, type Collection, type Comparison, type Doc, type Hunk, type Session } from "./api";
import { Disclosure } from "./Investigate";
import type { SourceRef } from "./SourceViewer";
import { Notice, versionDates, versionName } from "./ui";

const KIND = { changed: "Changed", added: "Added", removed: "Removed" };

export function Compare({ session, collection, docs, documentId, onSource, onRun }: {
  session: Session; collection: Collection; docs: Doc[]; documentId: string | null;
  onSource: (s: SourceRef) => void; onRun: (id: string) => void;
}) {
  const choices = docs.map((d) => ({ ...d, versions: d.versions.filter((v) => v.status === "ready") }))
    .filter((d) => d.versions.length > 1);
  const [did, setDid] = useState(documentId ?? choices[0]?.id ?? "");
  const doc = choices.find((d) => d.id === did) ?? choices[0];
  const [pair, setPair] = useState<[string, string]>(["", ""]);
  const [data, setData] = useState<Comparison | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { if (documentId) setDid(documentId); }, [documentId]);
  useEffect(() => { if (doc) setPair([doc.versions[1]!.id, doc.versions[0]!.id]); }, [doc?.id]);
  const [old, now] = pair;
  useEffect(() => {
    setData(null);
    setError(null);
    if (!old || !now || old === now) return;
    let current = true;
    api.get<Comparison>(`compare?old=${old}&new=${now}`)
      .then((d) => current && setData(d), (e) => current && setError(message(e)));
    return () => { current = false; };
  }, [old, now]);

  if (!doc) {
    return (
      <div className="empty">
        <h1>Compare versions</h1>
        <p>No document here has two ready versions. In the Library, add a revised version to a document.</p>
      </div>
    );
  }
  const interpret = () =>
    api.post<{ id: string }>("runs", {
      collection_id: collection.id, kind: "change",
      question: `What changed in “${doc.title}” between these two versions, and what does it mean in practice?`,
      scope: { mode: "versions", version_ids: pair },
    }).then((r) => onRun(r.id), (e) => setError(message(e)));
  const select = (label: string, i: 0 | 1) => (
    <label>
      {label}
      <select value={pair[i]} onChange={(e) => setPair(i ? [pair[0], e.target.value] : [e.target.value, pair[1]])}>
        {doc.versions.map((v) => <option key={v.id} value={v.id}>{versionName(v)}</option>)}
      </select>
    </label>
  );

  return (
    <>
      <h1>Compare versions</h1>
      <div className="pickers">
        <label>
          Document
          <select value={doc.id} onChange={(e) => setDid(e.target.value)}>
            {choices.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}
          </select>
        </label>
        {select("Before", 0)}
        {select("After", 1)}
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {old === now && <Notice>Choose two different versions.</Notice>}
      {!data && !error && old !== now && <p role="status" className="loading">Comparing the stored text…</p>}
      {data && (
        <>
          <p>
            <strong>{data.hunks.length + data.not_shown} {data.hunks.length + data.not_shown === 1 ? "change" : "changes"}</strong> in the text.
            These are exact differences, found without AI.
          </p>
          <div className="hunk-head" aria-hidden="true">
            <div>{versionName(data.old)}<small>{versionDates(data.old)}</small></div>
            <div>{versionName(data.new)}<small>{versionDates(data.new)}</small></div>
          </div>
          <ol className="hunks">
            {data.hunks.map((h, i) => (
              <li key={i}>
                <h2>{KIND[h.kind]}</h2>
                <div className="sides">
                  <SideBox h={h} side="before" version={data.old.id} label="Before" onSource={onSource} />
                  <SideBox h={h} side="after" version={data.new.id} label="After" onSource={onSource} />
                </div>
              </li>
            ))}
          </ol>
          {data.not_shown > 0 && <p>{data.not_shown} more changes are not shown.</p>}
          {data.hunks.length > 0 && (
            <section className="interpretation">
              <h2>What does this mean?</h2>
              <p>The agent can explain the changes and cite both versions. The explanation is an interpretation.</p>
              <Disclosure session={session} />
              <button type="button" className="primary" disabled={!session.ai.available || !session.runs_remaining}
                onClick={() => void interpret()}>Explain these changes</button>
            </section>
          )}
        </>
      )}
    </>
  );
}

function SideBox({ h, side, version, label, onSource }: {
  h: Hunk; side: "before" | "after"; version: string; label: string; onSource: (s: SourceRef) => void;
}) {
  const s = h[side];
  const skip = side === "before" ? "added" : "removed";
  return (
    <div className={`side ${side}${s ? "" : " none"}`}>
      <span className="side-label">{label}</span>
      {s ? (
        <>
          <div className="source-text">
            {h.words
              ? h.words.filter((w) => w.op !== skip).map((w, i) =>
                w.op === "same" ? <span key={i}>{w.text}</span>
                  : w.op === "removed" ? <del key={i}>{w.text}</del> : <ins key={i}>{w.text}</ins>)
              : side === "before" ? <del>{s.text}</del> : <ins>{s.text}</ins>}
          </div>
          <p className="meta">
            {s.location}{" "}
            {s.end - s.start <= 5000 && (
              <button type="button" className="link" onClick={() => onSource({ version_id: version, start: s.start, end: s.end })}>Open in context</button>
            )}
          </p>
        </>
      ) : <p className="meta">{side === "before" ? "Not in this version" : "No longer present"}</p>}
    </div>
  );
}
