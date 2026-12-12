// Policies (read-only): the knowledge base the adjudication uses, its clauses, and a live hybrid RAG search.
import { useState, type FormEvent } from 'react';
import { searchPolicy, type PolicyHit } from '../services/api.ts';
import type { PolicySummary } from '../types/claims.ts';

const score = (value: number | null | undefined, digits = 3) => (value == null ? '—' : value.toFixed(digits));

function SearchResults({ hits }: { hits: PolicyHit[] }) {
  return (
    <section aria-label="Search results">
      <h3>Results</h3>
      {hits.length === 0 && <p>No clause matched this query.</p>}
      {hits.map((hit) => (
        <article key={hit.record_id}>
          <strong>{hit.citation?.clause_id ?? hit.record_id}</strong>
          {hit.section && ` · ${hit.section}`}
          {!hit.binding && ' · advisory example'}
          <span className="muted"> · fused {score(hit.relevance_score, 4)} · dense {score(hit.dense_score)} · BM25 {score(hit.bm25_score)}</span>
          <p>{hit.excerpt}</p>
        </article>
      ))}
    </section>
  );
}

function ClauseList({ policy }: { policy: PolicySummary }) {
  return (
    <>
      <h3>Clauses ({policy.clauses.length})</h3>
      {policy.clauses.map((clause) => (
        <article key={clause.clause_id}>
          <strong>{clause.clause_id}</strong>
          {clause.section && ` · ${clause.section}`}
          {clause.page && ` · page ${clause.page}`}
          <p>{clause.text}</p>
        </article>
      ))}
      {policy.unsupported_notes.length > 0 && (
        <>
          <h3>Not supported by the rules engine</h3>
          <ul>{policy.unsupported_notes.map((note) => <li key={note}>{note}</li>)}</ul>
        </>
      )}
    </>
  );
}

// One selected policy: a search box, the search results and all its clauses.
function PolicyDetail({ policy }: { policy: PolicySummary }) {
  const [hits, setHits] = useState<PolicyHit[] | null>(null);
  const [error, setError] = useState('');
  const [searching, setSearching] = useState(false);

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const query = String(new FormData(event.currentTarget).get('query')).trim();
    if (!query) return;
    setSearching(true);
    setHits(null);
    setError('');
    try {
      setHits(await searchPolicy(policy, query));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Search failed.');
    } finally {
      setSearching(false);
    }
  }

  return (
    <section className="register policy-panel">
      <h2>{policy.title}</h2>
      <p className="muted">
        {policy.policy_id} · version {policy.policy_version} · Synthetic · {policy.status}
      </p>
      {policy.provenance && (
        <p className="muted">
          Source: {policy.provenance}
          {policy.url && <> (<a className="link" href={policy.url}>link</a>)</>}
        </p>
      )}

      <form className="policy-search" onSubmit={search}>
        <label>Search this policy (hybrid RAG)
          <input name="query" type="search" required maxLength={1000} placeholder="e.g. cosmetic surgery, food charges, waiting period" />
        </label>
        <button className="primary" disabled={searching}>{searching ? 'Searching…' : 'Search'}</button>
      </form>
      {error && <p role="alert">{error}</p>}
      {hits && <SearchResults hits={hits} />}

      <ClauseList policy={policy} />
    </section>
  );
}

interface Props {
  policies: PolicySummary[];
  loading: boolean;
  error: string | null;
  reload: () => Promise<void>;
}

const COLUMNS = ['Name', 'Version', 'Source', 'Effective from', 'Effective through', 'Clauses', 'Status'];

export function PoliciesPage({ policies, loading, error, reload }: Props) {
  const [selected, setSelected] = useState<PolicySummary | null>(null);
  return (
    <div className="canvas policies">
      <div className="title-row"><h1>Policies</h1></div>
      {error && <p role="alert">{error} <button className="link" onClick={() => void reload()}>Retry</button></p>}
      {loading && <p role="status">Loading policies…</p>}
      <section className="register table-scroll">
        <table aria-label="Policy catalog">
          <thead>
            <tr>{COLUMNS.map((label) => <th key={label}>{label}</th>)}</tr>
          </thead>
          <tbody>
            {policies.map((p) => (
              <tr key={p.policy_id + '/' + p.policy_version}>
                <td><button className="link" onClick={() => setSelected(p)}>{p.title}</button></td>
                <td>{p.policy_version}</td>
                <td>Synthetic</td>
                <td>{p.effective_from ?? 'Unverified'}</td>
                <td>{p.effective_through ?? 'Unverified'}</td>
                <td>{p.clauses.length}</td>
                <td>{p.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {selected && <PolicyDetail key={selected.policy_id + '/' + selected.policy_version} policy={selected} />}
    </div>
  );
}
