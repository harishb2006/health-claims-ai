import type { ChangeEvent } from 'react';
import type { AttachedDocument } from '../hooks/useAdjudication.ts';

interface DocumentUploaderProps {
  documents: AttachedDocument[];
  uploadError: string | null;
  onAddFiles: (files: FileList) => void;
  onRemoveFile: (localId: string) => void;
  onPreviewExtract: (localId: string) => void;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DocumentUploader({
  documents,
  uploadError,
  onAddFiles,
  onRemoveFile,
  onPreviewExtract,
}: DocumentUploaderProps) {
  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    if (event.target.files && event.target.files.length > 0) {
      onAddFiles(event.target.files);
      event.target.value = '';
    }
  };

  return (
    <section
      aria-labelledby="supporting-docs-heading"
      className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 id="supporting-docs-heading" className="text-sm font-semibold text-slate-900">
            Supporting Documents (Optional)
          </h2>
          <p className="text-xs text-slate-500">
            TXT, native or scanned PDF, JPEG, PNG · max 5 MiB per file · processed in request memory only.
          </p>
        </div>
      </div>

      <div className="mt-3">
        <label
          htmlFor="supporting-files"
          className="flex cursor-pointer flex-col items-center justify-center rounded-lg border border-dashed border-slate-300 bg-slate-50/70 px-4 py-4 text-center transition hover:border-teal-500 hover:bg-teal-50/30"
        >
          <span className="text-xs font-semibold text-teal-800">Select supporting files to attach</span>
          <span className="mt-0.5 text-[11px] text-slate-500">
            Accepted formats: .txt, .pdf, .png, .jpg, .jpeg
          </span>
          <input
            id="supporting-files"
            type="file"
            multiple
            accept=".txt,.pdf,.png,.jpg,.jpeg,text/plain,application/pdf,image/png,image/jpeg"
            onChange={handleFileChange}
            className="sr-only"
          />
        </label>
      </div>

      {uploadError && (
        <div role="alert" className="mt-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
          {uploadError}
        </div>
      )}

      {documents.length > 0 && (
        <ul className="mt-3 space-y-2.5">
          {documents.map((doc) => (
            <li key={doc.localId} className="rounded-lg border border-slate-200 bg-slate-50/60 p-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex min-w-0 items-start gap-3">
                  {doc.previewUrl && (
                    <img
                      src={doc.previewUrl}
                      alt={`Preview of ${doc.file.name}`}
                      className="h-14 w-14 shrink-0 rounded border border-slate-200 object-cover bg-white"
                    />
                  )}
                  <div className="min-w-0">
                    <p className="truncate text-xs font-semibold text-slate-900">{doc.file.name}</p>
                    <p className="text-[11px] text-slate-500">
                      {formatBytes(doc.file.size)} · {doc.file.type || 'application/octet-stream'}
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={doc.extracting}
                    onClick={() => onPreviewExtract(doc.localId)}
                    className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
                  >
                    {doc.extracting ? 'Extracting…' : 'Extract Preview'}
                  </button>
                  <button
                    type="button"
                    onClick={() => onRemoveFile(doc.localId)}
                    className="rounded-md border border-rose-200 bg-white px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50"
                  >
                    Remove
                  </button>
                </div>
              </div>

              {doc.extractError && (
                <div role="alert" className="mt-2 rounded border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs text-rose-800">
                  {doc.extractError}
                </div>
              )}

              {doc.extraction && (
                <div className="mt-2 rounded border border-slate-200 bg-white p-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-800">
                      Extracted {doc.extraction.pages.length} page(s)
                    </span>
                    {doc.extraction.has_uncertain_pages && (
                      <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-800">
                        Visual OCR · Uncertain
                      </span>
                    )}
                  </div>
                  <ul className="mt-1.5 space-y-1.5">
                    {doc.extraction.pages.map((p) => (
                      <li key={p.page} className="rounded bg-slate-50 p-2 text-slate-700">
                        <div className="text-[11px] font-medium text-slate-500">
                          Page {p.page} · {p.method} {p.uncertain ? '(uncertain)' : '(confirmed native text)'}
                        </div>
                        <pre className="mt-1 whitespace-pre-wrap break-words font-sans text-xs text-slate-800">
                          {p.text || '[No readable text on page]'}
                        </pre>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
