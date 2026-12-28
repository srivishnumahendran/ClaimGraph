# Collections, documents and versions

| Item | Meaning |
|---|---|
| Collection | A group of documents owned by one browser session, or the shared read-only demo |
| Document | A title with one or more versions |
| Version | One uploaded file. Its bytes, text and hash never change. Numbered 1, 2, 3 in upload order |
| Chunk | A slice of one version's text, with exact character offsets and a location |
| Citation | A version, character offsets, the exact quotation and its relation to a statement |

Each version records the file's SHA-256, upload time, optional label, optional document date and
page count. The document date is only what the uploader typed. It is never guessed.

## Which version is "latest"

The latest version is the **highest-numbered version that finished processing**. That is upload order,
not document date. While a new version is processing, or if it fails, the previous one stays latest.

A question can use the latest versions (the default), all versions, or versions the user picks. The
choice is turned into a list of version ids when the question is asked and saved with the answer.
Evidence from an older version is labelled in answers, the graph, the source viewer and exports. A newer
document is not treated as more authoritative.

## Locations

- **PDF:** the page index counts from 1 in file order. The printed page label is stored separately and
  shown only when the PDF defines one that differs.
- **Text and Markdown:** line numbers match the uploaded file. Markdown chunks also record their heading.

## Processing

Upload, then `load-source`, `extract-text`, `chunk`, `embed` and `write-index`.

- Text is normalised without changing the number of lines.
- Chunks target 700 characters, with a maximum of 1,100. They never cross a page or a Markdown heading,
  and they do not overlap.
- The index settings (model, revision, dimensions, pooling, prefix, chunker) are hashed into an id.
  Search uses only chunks with the current id. After changing a setting, run `admin reindex`.
- Chunk ids are derived from the version, settings and position. A repeated attempt writes the same
  rows in one transaction, so it cannot duplicate chunks.
- A job holds a 90-second lease that it renews as it works. If the worker dies, another attempt
  starts after the lease expires, up to three attempts. After that, the user sees an error and can retry.
- The same file in the same collection is stored once. A second upload reports the existing version.

Not supported: scanned PDFs (reported as "OCR required"), password-protected PDFs, Office files and
text that is not UTF-8.
