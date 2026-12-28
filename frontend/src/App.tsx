import { useCallback, useEffect, useState } from "react";
import { api, message, type Collection, type Doc, type Kind, type Scope, type Session } from "./api";
import { Compare } from "./Compare";
import { GraphView } from "./GraphView";
import { Investigate } from "./Investigate";
import { Library } from "./Library";
import { SourceViewer, type SourceRef } from "./SourceViewer";
import { Notice } from "./ui";

const VIEWS = [
  ["library", "Library"], ["ask", "Ask"], ["claim", "Check a claim"], ["compare", "Compare versions"],
  ["graph", "Evidence graph"],
] as const;
type View = (typeof VIEWS)[number][0];

function parseHash(): { view: View; id: string | null } {
  const [, view, id] = location.hash.split("/");
  return { view: VIEWS.some(([v]) => v === view) ? (view as View) : "ask", id: id || null };
}

const remember = (k: string, v: string) => { try { sessionStorage.setItem(k, v); } catch { /* storage off */ } };
const recall = (k: string) => { try { return sessionStorage.getItem(k); } catch { return null; } };

export interface Draft { question: string; scope: Scope }
const EMPTY: Draft = { question: "", scope: { mode: "latest", version_ids: [] } };

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [collections, setCollections] = useState<Collection[]>([]);
  const [cid, setCid] = useState<string | null>(recall("collection"));
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [route, setRoute] = useState(parseHash);
  const [source, setSource] = useState<SourceRef | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Record<string, Draft>>(() => JSON.parse(recall("drafts") ?? "{}"));

  const refreshSession = useCallback(async () => setSession(await api.get<Session>("session")), []);
  const refreshCollections = useCallback(async () => {
    const list = await api.get<Collection[]>("collections");
    setCollections(list);
    setCid((c) => (list.some((x) => x.id === c) ? c : (list[0]?.id ?? null)));
  }, []);
  const refreshDocs = useCallback(async () => {
    if (cid) setDocs(await api.get<Doc[]>(`collections/${cid}/documents`));
  }, [cid]);

  const load = useCallback(async () => {
    setError(null);
    try {
      await refreshSession();
      await refreshCollections();
    } catch (e) {
      setError(message(e));
    }
  }, [refreshSession, refreshCollections]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    addEventListener("hashchange", onHash);
    return () => removeEventListener("hashchange", onHash);
  }, []);
  useEffect(() => {
    if (!cid || !session) return;
    remember("collection", cid);
    setDocs(null);
    refreshDocs().catch((e) => setError(message(e)));
  }, [cid, session === null, refreshDocs]);
  useEffect(() => remember("drafts", JSON.stringify(drafts)), [drafts]);

  // Follow uploads until they finish.
  const pending = docs?.some((d) => d.versions.some((v) => v.status === "queued" || v.status === "processing"));
  useEffect(() => {
    if (!pending) return;
    const t = setInterval(() => refreshDocs().catch(() => undefined), 1500);
    return () => clearInterval(t);
  }, [pending, refreshDocs]);

  const collection = collections.find((c) => c.id === cid) ?? null;
  const go = (view: View, id?: string) => { location.hash = `/${view}${id ? `/${id}` : ""}`; };
  const draftFor = (kind: Kind) => drafts[`${cid}:${kind}`] ?? EMPTY;
  const setDraft = (kind: Kind, d: Draft) => setDrafts((all) => ({ ...all, [`${cid}:${kind}`]: d }));

  return (
    <>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>
        Skip to content
      </a>
      <header className="top">
        <div className="brand"><strong>ClaimGraph</strong><span>Answers you can trace to a passage</span></div>
        {collections.length > 0 && (
          <label className="collection-select">
            Collection
            <select value={cid ?? ""} onChange={(e) => { setCid(e.target.value); if (route.id) go(route.view); }}>
              {collections.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </label>
        )}
      </header>
      <nav aria-label="Main">
        {VIEWS.map(([v, label]) => (
          <a key={v} href={`#/${v}`} aria-current={route.view === v ? "page" : undefined}
            onClick={(e) => { e.preventDefault(); go(v); }}>{label}</a>
        ))}
      </nav>
      <main id="main" tabIndex={-1}>
        {error && (
          <Notice tone="error">{error} <button type="button" onClick={() => void load()}>Try again</button></Notice>
        )}
        {!session || !collection || !docs ? (
          !error && <p className="loading" role="status">Loading documents…</p>
        ) : route.view === "library" ? (
          <Library {...{ session, collection, collections, docs, refreshDocs, refreshCollections }}
            onSelect={setCid}
            onCompare={(id) => go("compare", id)}
            onReset={() => { setDrafts({}); setCid(null); void load(); }} />
        ) : route.view === "compare" ? (
          <Compare key={cid} {...{ session, collection, docs }} documentId={route.id} onSource={setSource}
            onRun={(id) => go("ask", id)} />
        ) : route.view === "graph" ? (
          <GraphView key={cid} collection={collection} onSource={setSource}
            onRun={(kind, id) => go(kind === "claim" ? "claim" : "ask", id)} />
        ) : (
          <Investigate key={`${cid}:${route.view}`} kind={route.view} {...{ session, collection, docs }}
            runId={route.id} draft={draftFor(route.view)} onDraft={(d) => setDraft(route.view as Kind, d)}
            onSource={setSource} onRun={(id) => go(route.view, id ?? undefined)}
            onFinished={() => refreshSession().catch(() => undefined)} />
        )}
      </main>
      {source && <SourceViewer source={source} onClose={() => setSource(null)} />}
    </>
  );
}
