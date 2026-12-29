import { useEffect, useRef, type ReactNode } from "react";
import type { Doc, Outcome, Relation, Scope, Version } from "./api";

export const OUTCOMES: Record<Outcome, { label: string; note: string; icon: string }> = {
  supported: {
    label: "Supported by the selected sources", icon: "●",
    note: "This is the model's judgement of the passages it found. It may have missed other relevant text. Read the cited passages before relying on it.",
  },
  conflicting: {
    label: "Conflicting evidence", icon: "◐",
    note: "The model judged that the passages it found disagree. Read them to check. A newer document is not automatically the more authoritative one.",
  },
  insufficient: {
    label: "Insufficient evidence", icon: "○",
    note: "The model did not find passages that settle this. That does not show that a claim is false.",
  },
};

export const RELATIONS: Record<Relation, string> = {
  supports: "Supports", conflicts: "Conflicts", related: "Related",
};

export function OutcomeBadge({ outcome }: { outcome: Outcome }) {
  const o = OUTCOMES[outcome];
  return (
    <span className={`badge ${outcome}`}>
      <span aria-hidden="true">{o.icon}</span> {o.label}
    </span>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "error" | "warn"; children: ReactNode }) {
  return (
    <div className={`notice ${tone}`} role={tone === "error" ? "alert" : undefined}>
      {children}
    </div>
  );
}

export const day = (iso: string) =>
  new Date(iso).toLocaleDateString("en-AU", { day: "numeric", month: "short", year: "numeric" });

export const versionName = (v: { number: number; label: string | null }) =>
  `Version ${v.number}${v.label ? ` (${v.label})` : ""}`;

export const size = (bytes: number) =>
  bytes < 1024 ** 2 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 ** 2).toFixed(1)} MB`;

export function OlderTag({ latest }: { latest: boolean | null | undefined }) {
  return latest === false ? <span className="tag older">Older version</span> : null;
}

/** A modal dialog using the browser's own focus trapping and Escape handling. */
export function Modal({ title, onClose, drawer, children }: {
  title: string; onClose: () => void; drawer?: boolean; children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    const opener = document.activeElement as HTMLElement | null;
    if (!d.open) d.showModal();
    return () => {
      d.close();
      opener?.focus?.();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      className={drawer ? "drawer" : "modal"}
      aria-label={title}
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onClick={(e) => e.target === ref.current && onClose()}
    >
      <div className="dialog-body">
        <header>
          <h2>{title}</h2>
          <button type="button" className="quiet" onClick={onClose}>Close</button>
        </header>
        {children}
      </div>
    </dialog>
  );
}

export const readyVersions = (docs: Doc[]) =>
  docs.flatMap((d) => d.versions.filter((v) => v.status === "ready").map((v) => ({ doc: d, v })));

export function ScopePicker({ docs, scope, onChange }: {
  docs: Doc[]; scope: Scope; onChange: (s: Scope) => void;
}) {
  const ready = readyVersions(docs);
  const latest = ready.filter(({ v }) => v.is_latest).length;
  const toggle = (id: string) =>
    onChange({
      mode: "versions",
      version_ids: scope.version_ids.includes(id)
        ? scope.version_ids.filter((x) => x !== id)
        : [...scope.version_ids, id],
    });
  const option = (mode: Scope["mode"], text: string, hint: string) => (
    <label className="choice">
      <input type="radio" name="scope" checked={scope.mode === mode}
        onChange={() => onChange({ ...scope, mode })} />
      <span>{text} <small>{hint}</small></span>
    </label>
  );
  return (
    <fieldset className="scope">
      <legend>Sources to use</legend>
      {option("latest", "Latest version of each document",
        `${latest} ${latest === 1 ? "document" : "documents"}, by upload order`)}
      {option("all", "All versions", `${ready.length} versions, older ones labelled`)}
      {option("versions", "Choose versions",
        scope.mode === "versions" ? `${scope.version_ids.length} selected` : "")}
      {scope.mode === "versions" && (
        <div className="version-list">
          {docs.map((d) => {
            const versions = d.versions.filter((v) => v.status === "ready");
            return versions.length > 0 && (
              <fieldset key={d.id}>
                <legend>{d.title}</legend>
                {versions.map((v) => (
                  <label className="choice" key={v.id}>
                    <input type="checkbox" checked={scope.version_ids.includes(v.id)}
                      onChange={() => toggle(v.id)} />
                    <span>{versionName(v)} {v.is_latest && <small>latest</small>}</span>
                  </label>
                ))}
              </fieldset>
            );
          })}
        </div>
      )}
    </fieldset>
  );
}

export function versionDates(v: Pick<Version, "document_date" | "uploaded_at">) {
  return `${v.document_date ? `Dated ${day(v.document_date)}` : "No document date given"}, uploaded ${day(v.uploaded_at)}`;
}
