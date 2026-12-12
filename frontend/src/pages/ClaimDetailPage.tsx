// Claim result: decision, amount breakdown, citations, and one row/tab per pipeline module (polls while running).
import { useEffect, useState } from 'react';
import { AiExplanations } from '../components/AiExplanations.tsx';
import { CitationList } from '../components/CitationList.tsx';
import { DecisionBadge } from '../components/DecisionBadge.tsx';
import { DecisionPanel } from '../components/DecisionPanel.tsx';
import { ModuleTable } from '../components/ModuleTable.tsx';
import { readClaim, type SavedClaim } from '../services/api.ts';
import { formatMoney } from '../services/format.ts';
import { MODULE_DESCRIPTIONS, MODULE_ICON } from '../services/modules.ts';
import { pollClaim } from '../services/pollClaim.ts';
import type { AdjudicationResponse, ModuleResult } from '../types/claims.ts';

const finished = (record: SavedClaim) => ['completed', 'failed'].includes(record.adjudication_status);

// Loads the claim once, then keeps re-reading it while it is still being processed.
function useClaim(recordId: string) {
  const [record, setRecord] = useState<SavedClaim | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    let stopPolling: (() => void) | undefined;
    const fail = (err: unknown) => setError(err instanceof Error ? err.message : 'Could not load the claim.');
    readClaim(recordId, controller.signal)
      .then((first) => {
        setRecord(first);
        if (!finished(first)) {
          stopPolling = pollClaim((signal) => readClaim(recordId, signal), (latest) => {
            setRecord(latest);
            setError('');
          }, fail);
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) fail(err);
      });
    return () => {
      controller.abort();
      stopPolling?.();
    };
  }, [recordId]);

  return { record, error };
}

// Saves the result to a .json file on the user's computer.
function downloadResult(claimId: string, result: AdjudicationResponse | null) {
  const file = new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(file);
  const link = document.createElement('a');
  link.href = url;
  link.download = `${claimId}.json`;
  link.click();
  URL.revokeObjectURL(url);
}

function HeaderCards({ record }: { record: SavedClaim }) {
  return (
    <div className="header-cards">
      <div><span>Decision</span><DecisionBadge decision={record.decision} status={record.adjudication_status} /></div>
      <div><span>Patient</span><strong>{record.patient_name ?? '—'}</strong></div>
      <div><span>Hospital</span><strong>{record.provider ?? '—'}</strong></div>
      <div>
        <span>Claim amount</span>
        <strong>{formatMoney(record.claimed_amount, record.currency)}</strong>
        <small>Approved: {formatMoney(record.approved_amount, record.currency)}</small>
      </div>
    </div>
  );
}

function ProgressCard({ steps }: { steps: SavedClaim['steps'] }) {
  const done = steps.filter((s) => s.status === 'completed').length;
  const percent = steps.length ? Math.round((100 * done) / steps.length) : 0;
  return (
    <section className="progress-card">
      <div className="progress-head">
        <strong>Evaluation progress</strong>
        <span>{done}/{steps.length} modules completed · {percent}%</span>
      </div>
      <div className="progress-bar-track">
        <div className={`progress-bar-fill ${percent === 100 ? 'done' : ''}`} style={{ width: `${percent}%` }} />
      </div>
    </section>
  );
}

// The tab for one pipeline step: what it checks and what it found.
function ModuleDetail({ module }: { module: ModuleResult }) {
  return (
    <div className="stack">
      <section className="card">
        <h3>
          <span className={`dot dot-${module.status}`} aria-hidden="true">{MODULE_ICON[module.status]}</span>{' '}
          {module.name}
        </h3>
        <p className="muted">{MODULE_DESCRIPTIONS[module.module_id]}</p>
        <p><strong>{module.summary}</strong></p>
        <ul className="details">{module.details.map((line, i) => <li key={i}>{line}</li>)}</ul>
      </section>
      <AiExplanations modules={[module]} />
      {module.citations.length > 0 && <CitationList citations={module.citations} />}
    </div>
  );
}

export function ClaimDetailPage({ recordId }: { recordId: string }) {
  const { record, error } = useClaim(recordId);
  const [tab, setTab] = useState('decision');

  if (!record) {
    return (
      <div className="canvas">
        {error ? <p className="notice" role="alert">{error}</p> : <p className="blank" role="status">Loading claim…</p>}
      </div>
    );
  }

  const result = record.result;
  const modules = result?.modules ?? [];
  const selected = modules.find((m) => m.module_id === tab);
  const tabs = [
    { id: 'decision', label: 'Decision' },
    ...modules.map((m) => ({ id: m.module_id, label: m.name })),
  ];

  return (
    <div className="canvas">
      <div className="title-row">
        <h1><a className="link" href="#/" aria-label="Back to claims">←</a> Claim {record.claim_id}</h1>
        {result && (
          <button type="button" className="primary" onClick={() => downloadResult(record.claim_id, result)}>
            Export JSON
          </button>
        )}
      </div>

      <HeaderCards record={record} />

      {record.adjudication_status === 'failed' && (
        <p className="notice" role="alert">
          {record.error_message} This is a processing failure, not a claim decision. Please submit the claim again.
        </p>
      )}
      {error && <p className="notice" role="alert">{error}</p>}

      <div className="tabs" role="tablist">
        {tabs.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'decision' && (
        <div className="stack">
          <ProgressCard steps={record.steps} />
          {result && <DecisionPanel result={result} />}
          <AiExplanations modules={modules} />
          <ModuleTable steps={record.steps} modules={modules} open={setTab} />
        </div>
      )}

      {selected && <ModuleDetail module={selected} />}
    </div>
  );
}
