import { useEffect, useRef, useState } from "react";
import { api, message, type Excerpt } from "./api";
import { Modal, Notice, OlderTag, versionDates, versionName } from "./ui";

export interface SourceRef { version_id: string; start: number; end: number }

export function SourceViewer({ source, onClose }: { source: SourceRef; onClose: () => void }) {
  const [data, setData] = useState<Excerpt | null>(null);
  const [error, setError] = useState<string | null>(null);
  const mark = useRef<HTMLElement>(null);
  useEffect(() => {
    api.get<Excerpt>(`versions/${source.version_id}/excerpt?start=${source.start}&end=${source.end}`)
      .then(setData, (e) => setError(message(e)));
  }, [source]);
  // Braces matter: current browsers return a promise here, and React would call it as clean-up.
  useEffect(() => { void mark.current?.scrollIntoView({ block: "center" }); }, [data]);
  return (
    <Modal title="Source passage" onClose={onClose} drawer>
      {error && (
        <Notice tone="warn">
          This source is unavailable. It may have been deleted since the answer was written.
        </Notice>
      )}
      {!data && !error && <p role="status">Loading the passage…</p>}
      {data && (
        <>
          <h3>{data.document_title}</h3>
          <p className="meta">
            {versionName({ number: data.version_number, label: data.version_label })}{" "}
            <OlderTag latest={data.is_latest} />
            <br />{data.location.text}
            <br />{versionDates(data)}
          </p>
          {!data.is_latest && (
            <Notice tone="warn">A later version of this document has been uploaded. This text may have changed.</Notice>
          )}
          <div className="source-text" tabIndex={0} role="region" aria-label="Passage in context">
            {data.before}<mark ref={mark}>{data.text}</mark>{data.after}
          </div>
          <p className="meta">File SHA-256 <code>{data.content_hash.slice(0, 16)}…</code></p>
        </>
      )}
    </Modal>
  );
}
