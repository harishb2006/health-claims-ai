// Claim result: decision, amount breakdown, citations, and one row/tab per pipeline module (polls while running).
import { useEffect, useState } from 'react';
import { CitationList } from '../components/CitationList.tsx';
import { DecisionBadge } from '../components/DecisionBadge.tsx';
import { DecisionPanel } from '../components/DecisionPanel.tsx';
import { ModuleTable } from '../components/ModuleTable.tsx';
import { readClaim, type SavedClaim } from '../services/api.ts';
import { formatMoney } from '../services/format.ts';
import { MODULE_DESCRIPTIONS, MODULE_ICON } from '../services/modules.ts';
import { pollClaim } from '../services/pollClaim.ts';

const finished = (record: SavedClaim) => ['completed', 'failed'].includes(record.adjudication_status);

export function ClaimDetailPage({ recordId }: { recordId: string }) {
  const [record, setRecord] = useState<SavedClaim | null>(null);
  const [error, setError] = useState('');
  const [tab, setTab] = useState('decision');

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

  if (!record) {
    return (
      <div className="canvas">
        {error ? <p className="notice" role="alert">{error}</p> : <p className="blank" role="status">Loading claim…</p>}
      </div>
    );
  }

  const result = record.result;
  const modules = result?.modules ?? [];
  const done = record.steps.filter((s) => s.status === 'completed').length;
  const selected = modules.find((m) => m.module_id === tab);
  const percent = record.steps.length ? Math.round((100 * done) / record.steps.length) : 0;

  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `${record!.claim_id}.json`;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="canvas">
      <div className="title-row">
        <h1><a className="link" href="#/" aria-label="Back to claims">←</a> Claim {record.claim_id}</h1>
        {result && <button type="button" className="primary" onClick={download}>Export JSON</button>}
      </div>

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

      {record.adjudication_status === 'failed' && (
        <p className="notice" role="alert">
          {record.error_message} This is a processing failure, not a claim decision. Please submit the claim again.
        </p>
      )}
      {error && <p className="notice" role="alert">{error}</p>}

      <div className="tabs" role="tablist">
        {[{ id: 'decision', label: 'Decision' }, ...modules.map((m) => ({ id: m.module_id, label: m.name }))].map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'decision' && (
        <div className="stack">
          <section className="progress-card">
            <div className="progress-head">
              <strong>Evaluation progress</strong>
              <span>{done}/{record.steps.length} modules completed · {percent}%</span>
            </div>
            <div className="progress-bar-track">
              <div className={`progress-bar-fill ${percent === 100 ? 'done' : ''}`} style={{ width: `${percent}%` }} />
            </div>
          </section>
          {result && <DecisionPanel result={result} />}
          <ModuleTable steps={record.steps} modules={modules} open={setTab} />
        </div>
      )}

      {selected && (
        <div className="stack">
          <section className="card">
            <h3>
              <span className={`dot dot-${selected.status}`} aria-hidden="true">{MODULE_ICON[selected.status]}</span>{' '}
              {selected.name}
            </h3>
            <p className="muted">{MODULE_DESCRIPTIONS[selected.module_id]}</p>
            <p><strong>{selected.summary}</strong></p>
            <ul className="details">{selected.details.map((line, i) => <li key={i}>{line}</li>)}</ul>
          </section>
          {selected.citations.length > 0 && <CitationList citations={selected.citations} />}
        </div>
      )}
    </div>
  );
}
