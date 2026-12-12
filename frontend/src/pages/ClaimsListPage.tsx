// Claims list: every saved claim with its decision; click a row to open it.
import { useEffect, useState } from 'react';
import { DecisionBadge } from '../components/DecisionBadge.tsx';
import { deleteClaim, listClaims, type ClaimSummary } from '../services/api.ts';
import { formatMoney } from '../services/format.ts';
import { goTo } from '../services/route.ts';

const DECISIONS = ['Approve', 'Partially Approve', 'Reject', 'Needs More Information'];
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });

export function ClaimsListPage() {
  const [search, setSearch] = useState('');
  const [decision, setDecision] = useState('');
  const [rows, setRows] = useState<ClaimSummary[] | null>(null);
  const [error, setError] = useState('');
  const [version, setVersion] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    listClaims(search, decision, controller.signal)
      .then((found) => {
        setRows(found);
        setError('');
      })
      .catch((err: Error) => {
        if (!controller.signal.aborted) setError(err.message);
      });
    return () => controller.abort();
  }, [search, decision, version]);

  async function remove(row: ClaimSummary) {
    if (!window.confirm(`Delete claim ${row.claim_id}?`)) return;
    try {
      await deleteClaim(row.id);
      setVersion((v) => v + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.');
    }
  }

  return (
    <div className="canvas">
      <div className="title-row">
        <h1>Claims</h1>
        <a className="primary" href="#/new">＋ New claim</a>
      </div>
      <section className="register">
        <div className="tools">
          <input aria-label="Search by claim ID" placeholder="Search claim ID" value={search}
            onChange={(e) => setSearch(e.target.value)} />
          <select aria-label="Filter by decision" value={decision} onChange={(e) => setDecision(e.target.value)}>
            <option value="">All decisions</option>
            {DECISIONS.map((d) => <option key={d}>{d}</option>)}
          </select>
          <button type="button" className="refresh" onClick={() => setVersion((v) => v + 1)}>Refresh</button>
        </div>
        {error && <p className="notice" role="alert">{error}</p>}
        {rows === null && !error && <p className="blank" role="status">Loading claims…</p>}
        {rows?.length === 0 && <p className="blank">No claims yet. Create one with “New claim”.</p>}
        {rows && rows.length > 0 && (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  {['Claim ID', 'Patient', 'Hospital', 'Claimed', 'Approved', 'Decision', 'Created', ''].map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id} className="claim-row" onClick={() => goTo(`/claims/${row.id}`)}>
                    <td><a className="link" href={`#/claims/${row.id}`}>{row.claim_id}</a></td>
                    <td>{row.patient_name ?? '—'}</td>
                    <td>{row.provider ?? '—'}</td>
                    <td>{formatMoney(row.claimed_amount, row.currency)}</td>
                    <td>{formatMoney(row.approved_amount, row.currency)}</td>
                    <td><DecisionBadge decision={row.decision} status={row.adjudication_status} /></td>
                    <td>{dateFormat.format(new Date(row.created_at))}</td>
                    <td>
                      <button type="button" className="btn-danger-xs" onClick={(e) => {
                        e.stopPropagation();
                        void remove(row);
                      }}>
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
