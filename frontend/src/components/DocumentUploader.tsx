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
    <div className="uploader-box">
      <label htmlFor="supporting-files" className="uploader-drop">
        <span>Attach supporting bill or image</span>
        <small>TXT, PDF, JPEG, PNG · max 5 MiB · request memory only</small>
        <input
          id="supporting-files"
          type="file"
          multiple
          accept=".txt,.pdf,.png,.jpg,.jpeg,text/plain,application/pdf,image/png,image/jpeg"
          onChange={handleFileChange}
          className="sr-only"
        />
      </label>

      {uploadError && (
        <div role="alert" className="uploader-error">
          {uploadError}
        </div>
      )}

      {documents.length > 0 && (
        <ul className="uploader-list">
          {documents.map((doc) => (
            <li key={doc.localId} className="uploader-item">
              <div className="uploader-row">
                <div className="uploader-meta">
                  {doc.previewUrl && (
                    <img
                      src={doc.previewUrl}
                      alt={`Preview of ${doc.file.name}`}
                      className="uploader-thumb"
                    />
                  )}
                  <div className="min-w-0">
                    <p className="truncate font-semibold">{doc.file.name}</p>
                    <small>{formatBytes(doc.file.size)} · {doc.file.type || 'application/octet-stream'}</small>
                  </div>
                </div>

                <div className="uploader-actions">
                  <button
                    type="button"
                    disabled={doc.extracting}
                    onClick={() => onPreviewExtract(doc.localId)}
                  >
                    {doc.extracting ? 'Extracting…' : 'Extract Preview'}
                  </button>
                  <button
                    type="button"
                    className="danger"
                    onClick={() => onRemoveFile(doc.localId)}
                  >
                    Remove
                  </button>
                </div>
              </div>

              {doc.extractError && (
                <div role="alert" className="uploader-error">
                  {doc.extractError}
                </div>
              )}

              {doc.extraction && (
                <div className="uploader-preview">
                  <div className="uploader-preview-head">
                    <span>Extracted {doc.extraction.pages.length} page(s)</span>
                    {doc.extraction.has_uncertain_pages && (
                      <span className="uncertain-pill">Visual OCR · Uncertain</span>
                    )}
                  </div>
                  <ul>
                    {doc.extraction.pages.map((p) => (
                      <li key={p.page}>
                        <small>
                          Page {p.page} · {p.method} {p.uncertain ? '(uncertain)' : '(native)'}
                        </small>
                        <pre>{p.text || '[No readable text on page]'}</pre>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
