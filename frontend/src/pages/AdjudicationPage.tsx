import { PoliciesPage } from "./PoliciesPage.tsx";
import { useCallback, useEffect, useRef, useState } from 'react';
import { ClaimForm } from '../components/ClaimForm.tsx';
import { DecisionDashboard } from '../components/DecisionDashboard.tsx';
import { useAdjudication } from '../hooks/useAdjudication.ts';
import {
  deleteClaim,
  listClaims,
  readClaim,
  type ClaimSummary,
  type SavedClaim,
} from '../services/api.ts';
import { pollClaim } from '../services/pollClaim.ts';
import { formatMoney } from '../services/format.ts';
import './workspace.css';

const outcomes = ['Approve', 'Partially Approve', 'Reject', 'Needs More Information'] as const;
const errorText = (err: unknown) => (err instanceof Error ? err.message : 'Request failed.');
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });

interface ProgressPanelProps {
  record: SavedClaim;
}

function ProgressPanel({ record }: ProgressPanelProps) {
  const isRunning =
    record.adjudication_status === 'pending' || record.adjudication_status === 'processing';
  const isFailed = record.adjudication_status === 'failed';
  const isDone = record.adjudication_status === 'completed';

  const content = (
    <>
      <div className="progress-head">
        <div>
          <strong className="text-sm text-slate-900">
            {isRunning
              ? 'Adjudication in Progress…'
              : isFailed
                ? 'Adjudication Failed'
                : 'Adjudication Pipeline Completed'}
          </strong>
          <p className="text-xs text-slate-500">
            Claim {record.claim_id} · {record.progress}% complete
          </p>
        </div>
        <span
          className={`status ${
            isDone ? 's0' : isFailed ? 's-fail' : 's-proc'
          }`}
        >
          {isRunning ? `Processing (${record.progress}%)` : isFailed ? 'Failed' : 'Completed'}
        </span>
      </div>

      <div
        className="progress-bar-track"
        role="progressbar"
        aria-valuenow={record.progress}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div
          className={`progress-bar-fill ${isDone ? 'done' : isFailed ? 'failed' : ''}`}
          style={{ width: `${Math.max(isRunning ? 8 : 0, record.progress)}%` }}
        />
      </div>

      {record.steps.length > 0 && (
        <ul className="stage-list">
          {record.steps.map((step) => (
            <li key={step.key} className="stage-row">
              <div className="stage-left">
                <span aria-hidden="true" className={`stage-icon ${step.status}`}>
                  {step.status === 'completed'
                    ? '✓'
                    : step.status === 'running'
                      ? '↻'
                      : step.status === 'failed'
                        ? '✕'
                        : '○'}
                </span>
                <span>{step.label}</span>
              </div>
              <span className={`stage-status ${step.status}`}>{step.status}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  );

  if (isDone && record.steps.length > 0) {
    return (
      <details className="progress-card">
        <summary className="cursor-pointer text-xs font-bold uppercase tracking-wide text-slate-800">
          Pipeline Execution Progress · 100% Completed ({record.steps.length}/{record.steps.length} stages)
        </summary>
        <div className="mt-3">{content}</div>
      </details>
    );
  }

  return <section className="progress-card">{content}</section>;
}

interface HistoryProps {
  open: (claim: SavedClaim) => void;
  refresh: number;
}

function History({ open, refresh }: HistoryProps) {
  const [search, setSearch] = useState('');
  const [decision, setDecision] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [rows, setRows] = useState<ClaimSummary[]>([]);
  const [more, setMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const generation = useRef(0);

  const hasInFlight = rows.some(
    (r) => r.adjudication_status === 'pending' || r.adjudication_status === 'processing',
  );

  useEffect(() => {
    const controller = new AbortController();
    const requestGen = ++generation.current;
    const timer = setTimeout(() => {
      setLoading(true);
      setError('');
      listClaims(search, decision, undefined, controller.signal, dateFrom || undefined, dateTo || undefined)
        .then((data) => {
          if (!controller.signal.aborted && requestGen === generation.current) {
            setRows(data);
            setMore(data.length === 50);
          }
        })
        .catch((err) => {
          if (!controller.signal.aborted && requestGen === generation.current) {
            setError(errorText(err));
          }
        })
        .finally(() => {
          if (!controller.signal.aborted && requestGen === generation.current) {
            setLoading(false);
          }
        });
    }, 150);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [search, decision, dateFrom, dateTo, retry, refresh]);

  useEffect(() => {
    if (!hasInFlight) return;
    const id = setTimeout(() => setRetry((v) => v + 1), 1500);
    return () => clearTimeout(id);
  }, [hasInFlight, rows]);

  const handleOpenClaim = useCallback(
    async (recordId: string) => {
      setOpeningId(recordId);
      setError('');
      try {
        const record = await readClaim(recordId);
        open(record);
      } catch (err) {
        setError(errorText(err));
      } finally {
        setOpeningId(null);
      }
    },
    [open],
  );

  const handleDeleteClaim = useCallback(async (recordId: string) => {
    setDeletingId(recordId);
    setError('');
    try {
      await deleteClaim(recordId);
      setRows((prev) => prev.filter((row) => row.id !== recordId));
      setConfirmDeleteId(null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setDeletingId(null);
    }
  }, []);

  const renderStatusPill = (row: ClaimSummary) => {
    if (row.adjudication_status === 'pending' || row.adjudication_status === 'processing') {
      return <span className="status s-proc">Processing ({row.progress}%)</span>;
    }
    if (row.adjudication_status === 'failed') {
      return <span className="status s-fail">Failed</span>;
    }
    if (!row.decision) {
      return <span className="status s3">Completed</span>;
    }
    return <span className={`status s${outcomes.indexOf(row.decision)}`}>{row.decision}</span>;
  };

  return (
    <section aria-label="Saved claims" className="register">
      <div className="tools">
        <label className="search">
          <span aria-hidden="true">⌕</span>
          <input
            aria-label="Search by claim reference"
            maxLength={120}
            placeholder="Search Claim ID"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>

        <select
          aria-label="Filter by decision"
          value={decision}
          onChange={(e) => setDecision(e.target.value)}
        >
          <option value="">All Statuses</option>
          {outcomes.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </select>

        <div className="date-group">
          <input
            type="date"
            aria-label="Filter from date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
          />
          <span aria-hidden="true">–</span>
          <input
            type="date"
            aria-label="Filter to date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
          />
        </div>

        <button
          type="button"
          className="refresh"
          onClick={() => setRetry((v) => v + 1)}
          aria-label="Refresh claims"
        >
          ↻
        </button>
      </div>

      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Claim Reference</th>
              <th>Created At</th>
              <th>Status</th>
              <th>Claimed</th>
              <th>Approved Amount</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const isInFlight =
                row.adjudication_status === 'pending' || row.adjudication_status === 'processing';
              const isConfirming = confirmDeleteId === row.id;
              return (
                <tr
                  key={row.id}
                  className="claim-row"
                  onClick={() => void handleOpenClaim(row.id)}
                >
                  <td>
                    <button
                      type="button"
                      className="link"
                      disabled={openingId === row.id}
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleOpenClaim(row.id);
                      }}
                    >
                      {openingId === row.id ? `Opening ${row.claim_id}…` : row.claim_id}
                    </button>
                  </td>
                  <td>{dateFormat.format(new Date(row.created_at))}</td>
                  <td>{renderStatusPill(row)}</td>
                  <td>
                    {row.claimed_amount == null
                      ? '—'
                      : formatMoney(row.claimed_amount, row.currency).text}
                  </td>
                  <td>
                    {isInFlight
                      ? 'Calculating…'
                      : row.adjudication_status === 'failed'
                        ? 'Failed'
                        : row.approved_amount == null
                          ? 'Undetermined (Null)'
                          : formatMoney(row.approved_amount, row.currency).text}
                  </td>
                  <td onClick={(e) => e.stopPropagation()}>
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn-xs"
                        disabled={openingId === row.id}
                        onClick={() => void handleOpenClaim(row.id)}
                      >
                        {openingId === row.id ? 'Opening…' : 'View'}
                      </button>
                      {isConfirming ? (
                        <>
                          <button
                            type="button"
                            className="btn-danger-solid"
                            disabled={deletingId === row.id}
                            onClick={() => void handleDeleteClaim(row.id)}
                          >
                            {deletingId === row.id ? 'Deleting…' : 'Confirm'}
                          </button>
                          <button
                            type="button"
                            className="btn-xs"
                            disabled={deletingId === row.id}
                            onClick={() => setConfirmDeleteId(null)}
                          >
                            Cancel
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          className="btn-danger-xs"
                          onClick={() => setConfirmDeleteId(row.id)}
                        >
                          Delete
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {error && (
        <p role="alert" className="notice">
          {error}{' '}
          <button type="button" className="link" onClick={() => setRetry((v) => v + 1)}>
            Retry
          </button>
        </p>
      )}

      {!error && loading && rows.length === 0 ? (
        <p role="status" className="blank">
          Loading claims…
        </p>
      ) : !error && rows.length === 0 ? (
        <div className="blank">
          <span className="paper" aria-hidden="true">
            ≡
          </span>
          <h2>{search || decision || dateFrom || dateTo ? 'No matching claims' : 'No claims yet'}</h2>
          <p>
            {search || decision || dateFrom || dateTo
              ? 'Try clearing filters or searching another claim reference.'
              : 'Create a claim to adjudicate and store its verified decision here.'}
          </p>
        </div>
      ) : null}

      {more && (
        <button
          type="button"
          className="more"
          disabled={loading}
          onClick={() => {
            const tail = rows.at(-1)?.id;
            if (!tail) return;
            listClaims(
              search,
              decision,
              tail,
              undefined,
              dateFrom || undefined,
              dateTo || undefined,
            )
              .then((data) => {
                setRows((v) => [...v, ...data]);
                setMore(data.length === 50);
              })
              .catch((err) => setError(errorText(err)));
          }}
        >
          Load more claims
        </button>
      )}
    </section>
  );
}

export function AdjudicationPage() {
  const h = useAdjudication();
  const [policiesOpen, setPoliciesOpen] = useState(false);
  const modal = useRef<HTMLDialogElement>(null);
  const [record, setRecord] = useState<SavedClaim | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [detailDeleting, setDetailDeleting] = useState(false);
  const [detailConfirmDelete, setDetailConfirmDelete] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const openNewClaimModal = () => {
    h.resetForm();
    modal.current?.showModal();
  };

  async function submit() {
    const saved = await h.submitClaim();
    if (saved) {
      modal.current?.close();
      setDetailError(null);
      setDetailConfirmDelete(false);
      setRecord(saved);
      setRefresh((v) => v + 1);
    }
  }

  const recordId = record?.id;
  const recordStatus = record?.adjudication_status;

  useEffect(() => {
    if (!recordId || (recordStatus !== 'pending' && recordStatus !== 'processing')) {
      return;
    }
    return pollClaim(signal => readClaim(recordId, signal), latest => {
      setRecord(latest);
      setDetailError(null);
      if (latest.adjudication_status === 'completed' || latest.adjudication_status === 'failed') {
        setRefresh(v => v + 1);
      }
    }, err => setDetailError(errorText(err)));
  }, [recordId, recordStatus]);

  const handleDeleteCurrent = async () => {
    if (!record) return;
    setDetailDeleting(true);
    setDetailError(null);
    try {
      await deleteClaim(record.id);
      setRecord(null);
      setDetailConfirmDelete(false);
      setRefresh((v) => v + 1);
    } catch (err) {
      setDetailError(errorText(err));
    } finally {
      setDetailDeleting(false);
    }
  };

  return (
    <div className="workspace">
      <aside className="rail">
        <div className="mark" aria-label="Claims AI">
          ✚
        </div>
        <button
          type="button"
          aria-label="Claims dashboard"
          aria-current={!policiesOpen ? "page" : undefined}
          onClick={() => {
            setPoliciesOpen(false);
            setRecord(null);
            setDetailError(null);
            setDetailConfirmDelete(false);
          }}
        >
          <span aria-hidden="true">⌂</span>Home
        </button>
        <button type="button" aria-current={policiesOpen ? "page" : undefined} onClick={() => setPoliciesOpen(true)}>
          <span aria-hidden="true">▤</span>Policies
        </button>
      </aside>

      <main className="workmain">
        <header className="topbar">
          <div className="topbar-left">
            <strong>Claims AI</strong>
            <span className="demo-pill">Synthetic Demo Only</span>
          </div>
          <span className={`api-pill ${h.apiStatus}`}>
            {h.apiStatus === 'online'
              ? 'Backend Connected'
              : h.apiStatus === 'offline'
                ? 'Backend Offline'
                : 'Checking…'}
          </span>
        </header>

        {policiesOpen ? <PoliciesPage policies={h.policies} loading={h.catalogLoading} error={h.catalogError}
          reload={h.loadCatalog} /> : <div className="canvas">
          <div className="title-row">
            <div>
              {record && (
                <button
                  type="button"
                  className="link"
                  onClick={() => {
                    setRecord(null);
                    setDetailError(null);
                    setDetailConfirmDelete(false);
                  }}
                >
                  ← All claims
                </button>
              )}
              <h1>{record ? `Claim ${record.claim_id}` : 'Claims dashboard'}</h1>
            </div>
            <div className="row-actions">
              {record && (
                detailConfirmDelete ? (
                  <>
                    <button
                      type="button"
                      className="btn-danger-solid"
                      disabled={detailDeleting}
                      onClick={() => void handleDeleteCurrent()}
                    >
                      {detailDeleting ? 'Deleting…' : 'Confirm Delete'}
                    </button>
                    <button
                      type="button"
                      className="btn-xs"
                      disabled={detailDeleting}
                      onClick={() => setDetailConfirmDelete(false)}
                    >
                      Cancel
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="btn-danger-xs"
                    onClick={() => setDetailConfirmDelete(true)}
                  >
                    Delete Claim
                  </button>
                )
              )}
              <button type="button" className="primary" onClick={openNewClaimModal}>
                ＋ New Claim
              </button>
            </div>
          </div>

          {detailError && (
            <p role="alert" className="notice mb-3 rounded-lg">
              {detailError}
            </p>
          )}

          {record ? (
            <>
              <ProgressPanel record={record} />
              {record.adjudication_status === 'failed' ? (
                <section role="alert" className="rounded-xl border border-rose-300 bg-rose-50 p-5 text-rose-950">
                  <h2 className="text-sm font-semibold">Adjudication Failed</h2>
                  <p className="mt-1 text-xs text-rose-900">
                    {record.error_message || 'Claim adjudication failed.'}
                  </p>
                </section>
              ) : record.result ? (
                <DecisionDashboard
                  result={record.result}
                  submitting={false}
                  error={null}
                  policies={h.policies}
                  submittedPolicyId={h.submittedPolicyId}
                  submittedPolicyVersion={h.submittedPolicyVersion}
                  onBack={() => {
                    setRecord(null);
                    setDetailConfirmDelete(false);
                  }}
                  onNewClaim={openNewClaimModal}
                />
              ) : null}
            </>
          ) : (
            <History
              open={(saved) => {
                setDetailError(null);
                setDetailConfirmDelete(false);
                setRecord(saved);
              }}
              refresh={refresh}
            />
          )}
        </div>}
      </main>

      <dialog
        className="claim-modal"
        ref={modal}
        aria-labelledby="new-title"
        onCancel={(e) => {
          if (h.submitting) e.preventDefault();
        }}
      >
        <div className="modal-head">
          <h2 id="new-title">New Claim</h2>
          <button
            type="button"
            disabled={h.submitting}
            aria-label="Close new claim"
            onClick={() => modal.current?.close()}
          >
            ×
          </button>
        </div>
        <p className="modal-note">
          Create a claim and monitor real-time adjudication progress in the dashboard.
        </p>
        <fieldset disabled={h.submitting}>
          <label htmlFor="demo-sample-select">
            Demo sample (optional)
            <select
              id="demo-sample-select"
              value={h.selectedSampleId}
              onChange={(e) => {
                const sample = h.demoSamples.find((x) => x.sample_id === e.target.value);
                if (sample) h.selectDemoSample(sample);
                else h.resetForm();
              }}
            >
              <option value="">Enter a claim manually</option>
              {h.demoSamples.map((s) => (
                <option value={s.sample_id} key={s.sample_id}>
                  {s.title}
                </option>
              ))}
            </select>
          </label>
        </fieldset>

        {h.catalogError && (
          <p role="alert" className="notice">
            Catalog unavailable.{' '}
            <button type="button" className="link" onClick={() => void h.loadCatalog()}>
              Retry
            </button>
          </p>
        )}

        <ClaimForm
          form={h.form}
          policies={h.policies}
          documents={h.documents}
          uploadError={h.uploadError}
          submitting={h.submitting}
          onFieldChange={h.updateField}
          onAddFiles={h.addFiles}
          onRemoveFile={h.removeFile}
          onPreviewExtract={(id) => void h.previewDocumentExtraction(id)}
          onSubmit={() => void submit()}
        />

        {h.submitError && (
          <p className="notice" role="alert">
            {h.submitError}
          </p>
        )}
      </dialog>
    </div>
  );
}
