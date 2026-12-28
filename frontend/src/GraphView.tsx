import { useEffect, useMemo, useState } from "react";
import { api, message, type Collection, type Graph, type GraphNode, type Kind, type Relation } from "./api";
import { layout, neighbours, NODE } from "./graphLayout";
import type { SourceRef } from "./SourceViewer";
import { Notice, OlderTag, RELATIONS, versionName } from "./ui";

export function GraphView({ collection, onSource, onRun }: {
  collection: Collection; onSource: (s: SourceRef) => void; onRun: (kind: Kind, id: string) => void;
}) {
  const [graph, setGraph] = useState<Graph | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<"graph" | "list">(() => (matchMedia("(max-width: 800px)").matches ? "list" : "graph"));
  const [selected, setSelected] = useState<string | null>(null);
  useEffect(() => {
    api.get<Graph>(`collections/${collection.id}/graph`).then(setGraph, (e) => setError(message(e)));
  }, [collection.id]);

  const placed = useMemo(() => graph && layout(graph), [graph]);
  const lit = useMemo(() => (graph && selected ? neighbours(graph, selected) : null), [graph, selected]);
  if (error) return <Notice tone="error">{error}</Notice>;
  if (!graph || !placed) return <p role="status" className="loading">Loading the evidence graph…</p>;

  const byId = new Map(placed.nodes.map((n) => [n.id, n]));
  const links = graph.edges.filter((e) => e.relation !== "from");
  const open = (n: GraphNode) =>
    n.version_id && n.start != null && n.end != null && onSource({ version_id: n.version_id, start: n.start, end: n.end });
  const current = selected ? byId.get(selected) : null;

  return (
    <>
      <div className="heading">
        <div>
          <h1>Evidence graph</h1>
          <p>How the claims in your last 20 answers connect to passages, and passages to document versions.</p>
        </div>
        {graph.nodes.length > 0 && (
          <div className="segmented" role="group" aria-label="Show as">
            <button type="button" aria-pressed={mode === "graph"} onClick={() => setMode("graph")}>Graph</button>
            <button type="button" aria-pressed={mode === "list"} onClick={() => setMode("list")}>List</button>
          </div>
        )}
      </div>
      {graph.nodes.length === 0 ? (
        <div className="empty">
          <h2>Nothing to show yet</h2>
          <p>Ask a question or check a claim in this collection. Its evidence will appear here.</p>
        </div>
      ) : mode === "list" ? (
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Evidence list">
          <table>
            <thead><tr><th scope="col">Claim</th><th scope="col">Evidence</th><th scope="col">Passage</th><th scope="col">Source</th></tr></thead>
            <tbody>
              {links.map((e, i) => {
                const claim = byId.get(e.from)!;
                const p = byId.get(e.to)!;
                const v = byId.get(graph.edges.find((x) => x.from === p.id && x.relation === "from")!.to)!;
                return (
                  <tr key={i}>
                    <td data-label="Claim"><button type="button" className="link" onClick={() => onRun(claim.kind!, claim.run_id!)}>{claim.label}</button></td>
                    <td data-label="Evidence"><span className={`tag rel ${e.relation}`}>{RELATIONS[e.relation as Relation]}</span></td>
                    <td data-label="Passage" className="quote">{p.available ? p.label : "Source unavailable"}</td>
                    <td data-label="Source">
                      {v.label}, version {v.number} <OlderTag latest={v.is_latest} /><br /><small>{p.location}</small>
                      {p.available && <><br /><button type="button" className="link" onClick={() => open(p)}>Open in context</button></>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <>
          <ul className="legend">
            {(["supports", "conflicts", "related"] as const).map((r) => (
              <li key={r}><svg width="34" height="8" aria-hidden="true"><line x1="0" y1="4" x2="34" y2="4" className={`edge ${r}`} /></svg>{RELATIONS[r]}</li>
            ))}
          </ul>
          <div className="selection" aria-live="polite">
            {!current ? "Select an item to highlight what it is connected to."
              : current.type === "claim" ? <button type="button" onClick={() => onRun(current.kind!, current.run_id!)}>Open this answer</button>
              : current.type === "passage" ? (current.available ? <button type="button" onClick={() => open(current)}>Open this passage in context</button> : "This source was deleted.")
              : `${current.label}, ${current.available ? versionName({ number: current.number!, label: current.version_label ?? null }) : "deleted"}`}
          </div>
          <div className="graph-scroll" tabIndex={0} role="region" aria-label="Evidence graph">
            <div className="columns" style={{ width: placed.width }} aria-hidden="true">
              <span>Claims</span><span>Passages</span><span>Document versions</span>
            </div>
            <div className="graph" style={{ width: placed.width, height: placed.height }}>
              <svg width={placed.width} height={placed.height} aria-hidden="true">
                {graph.edges.map((e, i) => {
                  const a = byId.get(e.from)!;
                  const b = byId.get(e.to)!;
                  const x1 = a.x + NODE.width, y1 = a.y + NODE.height / 2, y2 = b.y + NODE.height / 2;
                  const mid = (x1 + b.x) / 2;
                  const dim = lit && !(lit.has(e.from) && lit.has(e.to));
                  return <path key={i} className={`edge ${e.relation}${dim ? " dim" : ""}`} d={`M${x1},${y1} C${mid},${y1} ${mid},${y2} ${b.x},${y2}`} />;
                })}
              </svg>
              {placed.nodes.map((n) => (
                <button key={n.id} type="button" title={n.label} aria-pressed={selected === n.id}
                  className={`node ${n.type} ${n.outcome ?? ""}${n.available === false ? " gone" : ""}${lit && !lit.has(n.id) ? " dim" : ""}`}
                  style={{ left: n.x, top: n.y, width: NODE.width, height: NODE.height }}
                  onClick={() => setSelected(selected === n.id ? null : n.id)}>
                  <span className="node-label">{n.type === "version" && !n.available ? `${n.label} (deleted)` : n.label}</span>
                  {n.type === "version" && n.available && (
                    <small>{versionName({ number: n.number!, label: n.version_label ?? null })} {n.is_latest ? "· latest" : "· older version"}</small>
                  )}
                </button>
              ))}
            </div>
          </div>
        </>
      )}
    </>
  );
}
