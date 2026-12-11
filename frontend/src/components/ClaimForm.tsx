import type { FormEvent } from 'react';
import type { AttachedDocument } from '../hooks/useAdjudication.ts';
import type { ClaimFormState, PolicySummary, TriStateBool } from '../types/claims.ts';
import { DocumentUploader } from './DocumentUploader.tsx';
import { PolicySelector } from './PolicySelector.tsx';

interface ClaimFormProps {
  form: ClaimFormState;
  policies: PolicySummary[];
  documents: AttachedDocument[];
  uploadError: string | null;
  submitting: boolean;
  onFieldChange: <K extends keyof ClaimFormState>(field: K, value: ClaimFormState[K]) => void;
  onAddFiles: (files: FileList) => void;
  onRemoveFile: (localId: string) => void;
  onPreviewExtract: (localId: string) => void;
  onSubmit: () => void;
  onReset: () => void;
}

export function ClaimForm({
  form,
  policies,
  documents,
  uploadError,
  submitting,
  onFieldChange,
  onAddFiles,
  onRemoveFile,
  onPreviewExtract,
  onSubmit,
  onReset,
}: ClaimFormProps) {
  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSubmit();
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <PolicySelector
        policies={policies}
        policyId={form.policy_id}
        policyVersion={form.policy_version}
        onPolicyChange={(value) => onFieldChange('policy_id', value)}
        onVersionChange={(value) => onFieldChange('policy_version', value)}
      />

      <section
        aria-labelledby="structured-claim-heading"
        className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
      >
        <h2 id="structured-claim-heading" className="text-sm font-semibold text-slate-900">
          Claim Details &amp; Clinical Narrative
        </h2>
        <p className="mt-0.5 text-xs text-slate-500">
          Leave fields blank when unknown rather than guessing; deterministic rules never infer missing values.
        </p>

        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="claim_id" className="block text-xs font-medium text-slate-700">
              Claim ID <span className="text-rose-600">*</span>
            </label>
            <input
              id="claim_id"
              type="text"
              required
              value={form.claim_id}
              onChange={(e) => onFieldChange('claim_id', e.target.value)}
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            />
          </div>

          <div>
            <label htmlFor="procedure" className="block text-xs font-medium text-slate-700">
              Service Category / Procedure
            </label>
            <input
              id="procedure"
              type="text"
              list="procedure-presets"
              value={form.procedure}
              onChange={(e) => onFieldChange('procedure', e.target.value)}
              placeholder="emergency, inpatient, other…"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            />
            <datalist id="procedure-presets">
              <option value="emergency" />
              <option value="inpatient" />
              <option value="other" />
              <option value="personal comfort item" />
            </datalist>
          </div>

          <div>
            <label htmlFor="claim_type" className="block text-xs font-medium text-slate-700">
              Claim Type (optional)
            </label>
            <input
              id="claim_type"
              type="text"
              value={form.claim_type}
              onChange={(e) => onFieldChange('claim_type', e.target.value)}
              placeholder="e.g. inpatient, emergency"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            />
          </div>

          <div>
            <label htmlFor="diagnosis" className="block text-xs font-medium text-slate-700">
              Diagnosis (optional)
            </label>
            <input
              id="diagnosis"
              type="text"
              value={form.diagnosis}
              onChange={(e) => onFieldChange('diagnosis', e.target.value)}
              placeholder="e.g. acute appendicitis"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            />
          </div>

          <div>
            <label htmlFor="active_member" className="block text-xs font-medium text-slate-700">
              Active Member Status
            </label>
            <select
              id="active_member"
              value={form.active_member}
              onChange={(e) => onFieldChange('active_member', e.target.value as TriStateBool)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            >
              <option value="">Unknown</option>
              <option value="true">Yes (Active)</option>
              <option value="false">No (Inactive)</option>
            </select>
          </div>

          <div>
            <label htmlFor="elective_cosmetic" className="block text-xs font-medium text-slate-700">
              Elective Cosmetic Treatment
            </label>
            <select
              id="elective_cosmetic"
              value={form.elective_cosmetic}
              onChange={(e) => onFieldChange('elective_cosmetic', e.target.value as TriStateBool)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            >
              <option value="">Unknown</option>
              <option value="false">No (Medically indicated)</option>
              <option value="true">Yes (Elective cosmetic)</option>
            </select>
          </div>

          <div>
            <label htmlFor="enrolled_on" className="block text-xs font-medium text-slate-700">
              Member Enrollment Date
            </label>
            <input
              id="enrolled_on"
              type="date"
              value={form.enrolled_on}
              onChange={(e) => onFieldChange('enrolled_on', e.target.value)}
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            />
          </div>

          <div>
            <label htmlFor="service_start" className="block text-xs font-medium text-slate-700">
              Service Start Date
            </label>
            <input
              id="service_start"
              type="date"
              value={form.service_start}
              onChange={(e) => onFieldChange('service_start', e.target.value)}
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            />
          </div>

          <div>
            <label htmlFor="service_end" className="block text-xs font-medium text-slate-700">
              Service End Date (optional)
            </label>
            <input
              id="service_end"
              type="date"
              value={form.service_end}
              onChange={(e) => onFieldChange('service_end', e.target.value)}
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            />
          </div>

          <div>
            <label htmlFor="currency" className="block text-xs font-medium text-slate-700">
              Currency
            </label>
            <select
              id="currency"
              value={form.currency}
              onChange={(e) => onFieldChange('currency', e.target.value)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            >
              <option value="">Unspecified</option>
              <option value="INR">INR</option>
              <option value="USD">USD</option>
              <option value="EUR">EUR</option>
            </select>
          </div>

          <div>
            <label htmlFor="billed_amount" className="block text-xs font-medium text-slate-700">
              Billed Amount
            </label>
            <input
              id="billed_amount"
              type="text"
              inputMode="decimal"
              value={form.billed_amount}
              onChange={(e) => onFieldChange('billed_amount', e.target.value)}
              placeholder="e.g. 10000.00"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm tabular-nums text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            />
          </div>

          <div>
            <label htmlFor="prior_annual_payments" className="block text-xs font-medium text-slate-700">
              Prior Annual Payments
            </label>
            <input
              id="prior_annual_payments"
              type="text"
              inputMode="decimal"
              value={form.prior_annual_payments}
              onChange={(e) => onFieldChange('prior_annual_payments', e.target.value)}
              placeholder="Blank = unknown (0.00 = confirmed zero)"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm tabular-nums text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            />
          </div>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="symptoms" className="block text-xs font-medium text-slate-700">
              Symptoms (comma-separated, optional)
            </label>
            <input
              id="symptoms"
              type="text"
              value={form.symptoms}
              onChange={(e) => onFieldChange('symptoms', e.target.value)}
              placeholder="e.g. fever, abdominal pain"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            />
          </div>

          <div>
            <label htmlFor="provider" className="block text-xs font-medium text-slate-700">
              Provider / Hospital (optional)
            </label>
            <input
              id="provider"
              type="text"
              value={form.provider}
              onChange={(e) => onFieldChange('provider', e.target.value)}
              placeholder="Synthetic provider name"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            />
          </div>
        </div>

        <div className="mt-3">
          <label htmlFor="narrative" className="block text-xs font-medium text-slate-700">
            Free-Text Claim Description (optional)
          </label>
          <textarea
            id="narrative"
            rows={3}
            value={form.narrative}
            onChange={(e) => onFieldChange('narrative', e.target.value)}
            placeholder="Describe treatment, dates, or billing context. Extracted entities are reconciled against structured fields."
            className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
          />
        </div>
      </section>

      <DocumentUploader
        documents={documents}
        uploadError={uploadError}
        onAddFiles={onAddFiles}
        onRemoveFile={onRemoveFile}
        onPreviewExtract={onPreviewExtract}
      />

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="submit"
          disabled={submitting}
          aria-busy={submitting}
          className="inline-flex flex-1 items-center justify-center rounded-lg bg-teal-700 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-teal-800 focus:outline-none focus:ring-2 focus:ring-teal-600 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60 sm:flex-none sm:px-6"
        >
          {submitting ? 'Adjudicating Claim…' : 'Adjudicate Claim'}
        </button>
        <button
          type="button"
          disabled={submitting}
          onClick={onReset}
          className="rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          Clear Form
        </button>
      </div>
    </form>
  );
}
