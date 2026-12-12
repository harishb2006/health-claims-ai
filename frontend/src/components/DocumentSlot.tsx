// One upload box for one document: choose a file, view it in a pop-up, or remove it.
import { useCallback, useState } from 'react';
import { ALLOWED_UPLOAD_EXTENSIONS, validateUploadFile } from '../services/format.ts';

interface Props {
  label: string;
  hint: string;
  file: File | undefined;
  onChange: (file: File | undefined) => void;
  onError: (message: string) => void;
}

// Force the type from the extension, so a preview only ever renders as an image, PDF or plain text.
function previewType(name: string) {
  const extension = name.slice(name.lastIndexOf('.') + 1).toLowerCase();
  if (extension === 'pdf') return 'application/pdf';
  if (extension === 'png') return 'image/png';
  if (extension === 'jpg' || extension === 'jpeg') return 'image/jpeg';
  return 'text/plain;charset=utf-8';
}

// A pop-up showing the chosen file from the browser's memory; nothing is sent anywhere to view it.
function Viewer({ file, label, onClose }: { file: File; label: string; onClose: () => void }) {
  const type = previewType(file.name);
  const open = useCallback((dialog: HTMLDialogElement | null) => {
    if (dialog && !dialog.open) dialog.showModal();
  }, []);
  const attach = useCallback((node: HTMLElement | null) => {
    if (!node) return;
    const url = URL.createObjectURL(new Blob([file], { type }));
    node.setAttribute('src', url);
    return () => URL.revokeObjectURL(url);
  }, [file, type]);

  return (
    // onClose also fires for the Esc key; a click on the dimmed backdrop targets the dialog itself.
    <dialog ref={open} className="viewer" aria-label={`${label}: ${file.name}`} onClose={onClose}
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="viewer-head">
        <strong>{label} · {file.name}</strong>
        <button type="button" className="viewer-close" aria-label="Close" onClick={onClose}>✕</button>
      </div>
      {type.startsWith('image/')
        ? <img ref={attach} className="viewer-body" alt={label} />
        : <iframe ref={attach} className="viewer-body" title={label} />}
    </dialog>
  );
}

export function DocumentSlot({ label, hint, file, onChange, onError }: Props) {
  const [viewing, setViewing] = useState(false);

  function pick(picked: File | undefined) {
    if (!picked) return;
    const problem = validateUploadFile(picked);
    onError(problem ?? '');
    if (!problem) onChange(picked);
  }

  return (
    <div className={`slot ${file ? 'slot-filled' : ''}`}>
      <h3>{label}</h3>
      <p className="muted">{hint}</p>
      {file ? (
        <>
          <p className="slot-file">
            <span>✓ {file.name} ({Math.ceil(file.size / 1024)} KB)</span>
            <span className="slot-actions">
              <button type="button" className="btn-xs" onClick={() => setViewing(true)}>
                View
              </button>
              <button type="button" className="btn-danger-xs" onClick={() => onChange(undefined)}>
                Remove
              </button>
            </span>
          </p>
          {viewing && <Viewer file={file} label={label} onClose={() => setViewing(false)} />}
        </>
      ) : (
        <label className="slot-pick">
          Choose PDF, image or text file
          <input
            type="file"
            aria-label={`Upload ${label}`}
            accept={ALLOWED_UPLOAD_EXTENSIONS.join(',')}
            onChange={(e) => pick(e.target.files?.[0])}
          />
        </label>
      )}
    </div>
  );
}
