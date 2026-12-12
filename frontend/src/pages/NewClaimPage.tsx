import { useState, type FormEvent } from 'react';
import { DocumentSlot } from '../components/DocumentSlot.tsx';
import { createClaim } from '../services/api.ts';
import { DOCUMENT_SLOTS, buildClaim, emptyForm, formProblem, type ClaimFormValues, type DocumentFiles } from '../services/claimForm.ts';
import { goTo } from '../services/route.ts';
import type { PolicySummary } from '../types/claims.ts';

interface Props {
  policies: PolicySummary[];
  policyError: string | null;
}

export function NewClaimPage({ policies, policyError }: Props) {
  const [step, setStep] = useState<1 | 2>(1);
  const [form, setForm] = useState(emptyForm);
  const [files, setFiles] = useState<DocumentFiles>({});
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);

  const bind = (name: keyof ClaimFormValues) => ({
    name,
    value: form[name],
    onChange: (e: { target: { value: string } }) => setForm((f) => ({ ...f, [name]: e.target.value })),
  });

  function next(event: FormEvent) {
    event.preventDefault();
    const problem = formProblem(form);
    setError(problem);
    if (!problem) setStep(2);
  }

  async function adjudicate() {
    setSending(true);
    setError('');
    try {
      const { claim, uploads } = buildClaim(form, files);
      const saved = await createClaim(claim, uploads);
      goTo(`/claims/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not submit the claim.');
      setSending(false);
    }
  }

  const missing = DOCUMENT_SLOTS.filter((slot) => !files[slot.type]);

  return (
    <div className="canvas">
      <div className="title-row">
        <h1>New claim</h1>
        <ol className="stepper">
          <li aria-current={step === 1 ? 'step' : undefined}>1. Claim details</li>
          <li aria-current={step === 2 ? 'step' : undefined}>2. Documents</li>
        </ol>
      </div>

      {step === 1 && (
        <form className="card stack" onSubmit={next}>
          <p className="muted">
            Fields marked * are needed for a payment decision. If you leave one blank, the claim is returned as
            “Needs More Information”.
          </p>
          {policyError && <p className="notice" role="alert">{policyError}</p>}
          <div className="form-grid">
            <label>Claim ID<input required {...bind('claim_id')} /></label>
            <label>Patient name<input required {...bind('patient_name')} /></label>
            <label>Member ID<input {...bind('member_id')} /></label>
            <label>Policy *
              <select required {...bind('policy')}>
                <option value="">Select a policy</option>
                {policies.map((p) => (
                  <option key={`${p.policy_id}|${p.policy_version}`} value={`${p.policy_id}|${p.policy_version}`}>
                    {p.title} ({p.policy_version}) — {p.status}
                  </option>
                ))}
              </select>
            </label>
            <label>Hospital<input {...bind('provider')} /></label>
            <label>Treatment category *
              <select {...bind('claim_type')}>
                <option value="">Unknown</option>
                <option value="inpatient">Inpatient</option>
                <option value="emergency">Emergency</option>
                <option value="other">Other (outpatient etc.)</option>
              </select>
            </label>
            <label>Procedure *<input {...bind('procedure')} /></label>
            <label>Diagnosis<input {...bind('diagnosis')} /></label>
            <label>Admission date *<input type="date" {...bind('service_start')} /></label>
            <label>Discharge date<input type="date" {...bind('service_end')} /></label>
            <label>Member enrolled on *<input type="date" {...bind('enrolled_on')} /></label>
            <label>Active member on service date *
              <select {...bind('active_member')}>
                <option value="">Unknown</option><option value="yes">Yes</option><option value="no">No</option>
              </select>
            </label>
            <label>Elective cosmetic treatment *
              <select {...bind('elective_cosmetic')}>
                <option value="">Unknown</option><option value="no">No</option><option value="yes">Yes</option>
              </select>
            </label>
            <label>Already paid this year *<input inputMode="decimal" {...bind('prior_annual_payments')} /></label>
            <label>Claimed amount *<input inputMode="decimal" {...bind('billed_amount')} /></label>
            <label>Currency<input maxLength={3} {...bind('currency')} /></label>
          </div>
          <label>Description<textarea rows={3} {...bind('narrative')} placeholder="What happened? (optional)" /></label>
          {error && <p className="notice" role="alert">{error}</p>}
          <div className="actions"><button type="submit" className="primary">Next: upload documents</button></div>
        </form>
      )}

      {step === 2 && (
        <div className="stack">
          <div className="slots">
            {DOCUMENT_SLOTS.map((slot) => (
              <DocumentSlot key={slot.type} label={slot.label} hint={slot.hint} file={files[slot.type]}
                onChange={(file) => setFiles((current) => ({ ...current, [slot.type]: file }))} onError={setError} />
            ))}
          </div>
          {missing.length > 0 && (
            <p className="muted">
              Not attached yet: {missing.map((slot) => slot.label).join(', ')}. You can still adjudicate; the result
              will ask for them.
            </p>
          )}
          {error && <p className="notice" role="alert">{error}</p>}
          <div className="actions">
            <button type="button" className="btn-xs" onClick={() => setStep(1)} disabled={sending}>Back</button>
            <button type="button" className="primary" onClick={() => void adjudicate()} disabled={sending}>
              {sending ? 'Submitting…' : 'Adjudicate claim'}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
