import { useId } from 'react';
import type { ClaimFormState, PolicySummary } from '../types/claims.ts';
import type { AttachedDocument } from '../hooks/useAdjudication.ts';
import { DocumentUploader } from './DocumentUploader.tsx';

interface Props {
  form: ClaimFormState;
  policies: PolicySummary[];
  documents: AttachedDocument[];
  uploadError: string | null;
  submitting: boolean;
  onFieldChange: <K extends keyof ClaimFormState>(field: K, value: ClaimFormState[K]) => void;
  onAddFiles: (files: FileList) => void;
  onRemoveFile: (id: string) => void;
  onPreviewExtract: (id: string) => void;
  onSubmit: () => void;
}

export function ClaimForm(p: Props) {
  const uid = useId();
  function input(key: keyof ClaimFormState, label: string, type = 'text', placeholder?: string) {
    return (
      <label htmlFor={uid + key}>
        {label}
        <input
          id={uid + key}
          type={type}
          value={p.form[key]}
          placeholder={placeholder}
          required={key === 'claim_id'}
          min={type === 'number' ? '0' : undefined}
          step={type === 'number' ? '0.01' : undefined}
          onChange={(e) => p.onFieldChange(key, e.target.value)}
        />
      </label>
    );
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        p.onSubmit();
      }}
    >
      <fieldset disabled={p.submitting} className="entry-fields">
        <div className="pair">
          {input('claim_id', 'Claim reference')}
          <label htmlFor={uid + 'policy_id'}>
            Policy (optional)
            <select
              id={uid + 'policy_id'}
              value={p.form.policy_id}
              onChange={(e) => {
                p.onFieldChange('policy_id', e.target.value);
                p.onFieldChange('policy_version', '');
              }}
            >
              <option value="">Detect from document / text</option>
              {p.policies.map((v) => (
                <option key={v.policy_id + v.policy_version} value={v.policy_id}>
                  {v.title}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="pair">
          {input('billed_amount', 'Claimed amount (optional)', 'number', 'Or extract from document')}
          {input('currency', 'Currency (optional)', 'text', 'e.g. INR')}
        </div>

        <label htmlFor={uid + 'narrative'}>
          Claim text / description (optional)
          <textarea
            id={uid + 'narrative'}
            rows={4}
            value={p.form.narrative}
            placeholder="Paste bill details, dates, service category, or clinical description — or upload a document below."
            onChange={(e) => p.onFieldChange('narrative', e.target.value)}
          />
        </label>

        <div className="uploader-section">
          <span className="uploader-heading">Supporting document or bill</span>
          <DocumentUploader
            documents={p.documents}
            uploadError={p.uploadError}
            onAddFiles={p.onAddFiles}
            onRemoveFile={p.onRemoveFile}
            onPreviewExtract={p.onPreviewExtract}
          />
        </div>

        <button type="submit" className="primary submit">
          {p.submitting ? 'Adjudicating…' : 'Create'}
        </button>
      </fieldset>
    </form>
  );
}
