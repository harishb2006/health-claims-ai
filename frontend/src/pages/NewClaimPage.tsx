// New claim: step 1 is the claim form, step 2 uploads the three documents, then adjudication starts.
import { useEffect, useState, type FormEvent } from 'react';
import { DocumentSlot } from '../components/DocumentSlot.tsx';
import { createClaim, listSamples, loadSample, type SampleCase } from '../services/api.ts';
import { DOCUMENT_SLOTS, buildClaim, emptyForm, formProblem, sampleToForm, type ClaimFormValues, type DocumentFiles, type DocumentSlotType } from '../services/claimForm.ts';
import { goTo } from '../services/route.ts';
import type { PolicySummary } from '../types/claims.ts';

interface Props {
  policies: PolicySummary[];
  policyError: string | null;
}

type Bind = (name: keyof ClaimFormValues) => {
  name: string;
  value: string;
  onChange: (e: { target: { value: string } }) => void;
};

interface PickerProps {
  samples: SampleCase[];
  selected: string;
  disabled: boolean;
  onPick: (name: string) => void;
}

// Dropdown that fills the whole form from a synthetic sample claim.
function SamplePicker({ samples, selected, disabled, onPick }: PickerProps) {
  return (
    <label>Load sample case
      <select value={selected} disabled={disabled}
        onChange={(e) => onPick(e.target.value)}>
        <option value="">None — I will type the claim</option>
        {samples.map((s) => (
          <option key={s.case} value={s.case}>
            {s.case.split('-')[0]} · {s.patient_name} · {s.procedure} ({s.files.length} documents)
          </option>
        ))}
      </select>
      <span className="muted">Sample synthetic input. It fills the form and attaches the documents; you can edit anything.</span>
    </label>
  );
}

// All the text boxes and dropdowns of step 1.
function ClaimFields({ bind, policies }: { bind: Bind; policies: PolicySummary[] }) {
  return (
    <>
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
    </>
  );
}

interface DocumentsProps {
  files: DocumentFiles;
  error: string;
  sending: boolean;
  onFile: (type: DocumentSlotType, file: File | undefined) => void;
  onError: (message: string) => void;
  onBack: () => void;
  onSubmit: () => void;
}

// Step 2: the three upload boxes and the button that starts adjudication.
function DocumentsStep({ files, error, sending, onFile, onError, onBack, onSubmit }: DocumentsProps) {
  const missing = DOCUMENT_SLOTS.filter((slot) => !files[slot.type]);

  return (
    <div className="stack">
      <div className="slots">
        {DOCUMENT_SLOTS.map((slot) => (
          <DocumentSlot key={slot.type} label={slot.label} hint={slot.hint} file={files[slot.type]}
            onChange={(file) => onFile(slot.type, file)} onError={onError} />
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
        <button type="button" className="btn-xs" onClick={onBack} disabled={sending}>Back</button>
        <button type="button" className="primary" onClick={onSubmit} disabled={sending}>
          {sending ? 'Submitting…' : 'Adjudicate claim'}
        </button>
      </div>
    </div>
  );
}

export function NewClaimPage({ policies, policyError }: Props) {
  const [step, setStep] = useState<1 | 2>(1);
  const [form, setForm] = useState(emptyForm);
  const [files, setFiles] = useState<DocumentFiles>({});
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const [samples, setSamples] = useState<SampleCase[]>([]);
  const [sampleName, setSampleName] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    // Samples are optional: without them the form still works, so a failure just hides the list.
    listSamples(controller.signal).then(setSamples).catch(() => {});
    return () => controller.abort();
  }, []);

  async function applySample(name: string) {
    setSampleName(name);
    const sample = samples.find((s) => s.case === name);
    if (!sample) return;
    setError('');
    try {
      const loaded = await loadSample(sample);
      const filled = sampleToForm(loaded.claim, loaded.files, policies);
      setForm(filled.form);
      setFiles(filled.files);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load the sample case.');
    }
  }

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
          {samples.length > 0 && (
            <SamplePicker samples={samples} selected={sampleName} disabled={policies.length === 0}
              onPick={(name) => void applySample(name)} />
          )}
          <ClaimFields bind={bind} policies={policies} />
          {error && <p className="notice" role="alert">{error}</p>}
          <div className="actions"><button type="submit" className="primary">Next: upload documents</button></div>
        </form>
      )}

      {step === 2 && (
        <DocumentsStep files={files} error={error} sending={sending} onError={setError}
          onFile={(type, file) => setFiles((current) => ({ ...current, [type]: file }))}
          onBack={() => setStep(1)} onSubmit={() => void adjudicate()} />
      )}
    </div>
  );
}
