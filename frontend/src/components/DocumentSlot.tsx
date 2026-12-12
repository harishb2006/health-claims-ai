import { ALLOWED_UPLOAD_EXTENSIONS, validateUploadFile } from '../services/format.ts';

interface Props {
  label: string;
  hint: string;
  file: File | undefined;
  onChange: (file: File | undefined) => void;
  onError: (message: string) => void;
}

export function DocumentSlot({ label, hint, file, onChange, onError }: Props) {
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
        <p className="slot-file">
          <span>✓ {file.name} ({Math.ceil(file.size / 1024)} KB)</span>
          <button type="button" className="btn-danger-xs" onClick={() => onChange(undefined)}>
            Remove
          </button>
        </p>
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
