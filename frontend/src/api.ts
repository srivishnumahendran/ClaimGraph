export type Outcome = "supported" | "conflicting" | "insufficient";
export type Kind = "ask" | "claim" | "change";
export type Relation = "supports" | "conflicts" | "related";

export interface Session {
  ai: { available: boolean; reason: string | null; model: string; provider: string; is_local: boolean };
  runs_remaining: number;
  limits: {
    max_upload_bytes: number; max_pages: number; max_collections: number; max_files: number;
    max_session_bytes: number; session_days: number; runs_per_day: number;
  };
  embedding: string;
  version: string;
}
export interface Collection {
  id: string; name: string; description: string; is_demo: boolean; documents: number; versions: number;
}
export interface Version {
  id: string; document_id: string; number: number; label: string | null; filename: string;
  media_type: string; byte_size: number; content_hash: string; document_date: string | null;
  uploaded_at: string; status: "queued" | "processing" | "ready" | "failed"; stage: string | null;
  error_code: string | null; error_message: string | null; notes: string[]; page_count: number | null;
  is_latest: boolean;
}
export interface Doc { id: string; title: string; versions: Version[] }
export interface Location { text: string }
export interface Scope { mode: "latest" | "all" | "versions"; version_ids: string[] }
export interface Citation {
  id: string; n: number; relation: Relation; quote: string | null; quote_start: number | null;
  quote_end: number | null; version_id: string | null; document_title: string; version_number: number;
  version_label: string | null; location: Location; available: boolean; was_latest: boolean;
  is_latest: boolean | null;
}
export interface Statement { id: string; text: string; unmatched_figures: string[]; citations: Citation[] }
export interface TraceStep {
  step: number; kind: "model" | "tool" | "check" | "limit"; name: string; outcome: string;
  args: Record<string, string | number>; detail: string; ms: number;
  evidence: { alias: string; version_id: string; start: number; end: number; source: string }[];
  tokens?: { input: number; output: number };
}
export interface Run {
  id: string; collection_id: string | null; collection_name: string; kind: Kind; question: string;
  scope: { mode: string; versions: { id: string; title: string; number: number; is_latest: boolean }[] };
  status: "queued" | "running" | "done" | "failed"; outcome: Outcome | null;
  interpretation: string | null; unresolved: string | null; notices: string[]; trace: TraceStep[];
  usage: { models?: string[]; model_calls?: number; tool_calls?: number; input_tokens?: number;
    cache_read_tokens?: number; cache_write_tokens?: number; output_tokens?: number; seconds?: number };
  error_code: string | null; error: string | null; created_at: string; statements: Statement[];
}
export type RunSummary = Pick<Run, "id" | "kind" | "question" | "status" | "outcome" | "created_at">;
export interface Excerpt {
  version_id: string; document_title: string; version_number: number; version_label: string | null;
  is_latest: boolean; document_date: string | null; uploaded_at: string; content_hash: string;
  location: Location; before: string; text: string; after: string;
}
export interface SearchHit {
  id: string; version_id: string; document_title: string; version_number: number;
  version_label: string | null; is_latest: boolean; text: string; location: Location;
  char_start: number; char_end: number;
}
interface Side { start: number; end: number; text: string; location: string }
export interface Hunk {
  kind: "changed" | "added" | "removed"; before: Side | null; after: Side | null;
  words: { op: "same" | "added" | "removed"; text: string }[] | null;
}
export interface Comparison { title: string; old: Version; new: Version; hunks: Hunk[]; not_shown: number }
export interface GraphNode {
  id: string; type: "claim" | "passage" | "version"; label: string; available?: boolean;
  run_id?: string; kind?: Kind; outcome?: Outcome; version_id?: string | null; start?: number | null;
  end?: number | null; location?: string; number?: number; version_label?: string | null;
  is_latest?: boolean | null;
}
export interface GraphEdge { from: string; to: string; relation: Relation | "from" }
export interface Graph { nodes: GraphNode[]; edges: GraphEdge[] }

export class ApiError extends Error {
  constructor(public code: string, message: string) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const form = body instanceof FormData;
  let r: Response;
  try {
    r = await fetch(`api/${path}`, {
      method,
      credentials: "same-origin",
      headers: { "X-ClaimGraph": "1", ...(body && !form ? { "Content-Type": "application/json" } : {}) },
      body: form ? body : body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("offline", "The server could not be reached. Check your connection and try again.");
  }
  if (r.status === 204) return undefined as T;
  const data = await r.json().catch(() => null);
  if (!r.ok) {
    const e = data?.error;
    throw new ApiError(e?.code ?? "internal", e?.message ?? "Something went wrong. Try again.");
  }
  return data as T;
}

export const api = {
  get: <T,>(path: string) => request<T>("GET", path),
  post: <T,>(path: string, body?: unknown) => request<T>("POST", path, body),
  del: (path: string) => request<void>("DELETE", path),
};

export const message = (e: unknown) =>
  e instanceof ApiError ? e.message : "Something went wrong. Try again.";
