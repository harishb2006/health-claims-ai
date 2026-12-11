import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import type { PolicySummary, PolicyClauseSummary } from '../types/claims.ts';
import { indexedClauses, policyIndexProgress, searchPolicy, uploadPolicy } from '../services/api.ts';
import type { PolicyHit } from '../services/api.ts';

function readable(error: unknown) {
  return error instanceof Error ? error.message : 'The request failed. Please retry.';
}

function PolicyDetail({ policy }: { policy: PolicySummary }) {
  const [clauses, setClauses] = useState<PolicyClauseSummary[] | null>(null);
  const [hits, setHits] = useState<PolicyHit[] | null>(null);
  const [error, setError] = useState('');
  const [searchError, setSearchError] = useState('');
  const [searching, setSearching] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    indexedClauses(policy, controller.signal).then(setClauses).catch(err => {
      if (!controller.signal.aborted) setError(readable(err));
    });
    return () => controller.abort();
  }, [policy]);

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const query = String(new FormData(event.currentTarget).get('query')).trim();
    if (!query) return;
    setSearching(true);
    setHits(null);
    setSearchError('');
    try { setHits(await searchPolicy(policy, query)); }
    catch (err) { setSearchError(readable(err)); }
    finally { setSearching(false); }
  }

  return <section className="register policy-panel">
    <h2>{policy.title}</h2>
    <p>{policy.policy_id} · {policy.policy_version} · {policy.status}</p>
    <form className="policy-search" onSubmit={search}>
      <label>Search this policy<input name="query" type="search" required maxLength={1000} /></label>
      <button className="primary" disabled={searching}>{searching ? 'Searching…' : 'Search'}</button>
    </form>
    {searchError && <p role="alert">{searchError}</p>}
    {hits && <section aria-label="Search results">
      <h3>Search results</h3>
      {hits.length === 0 && <p>No matching clauses.</p>}
      {hits.map(hit => <article key={hit.record_id}><strong>{hit.record_id}</strong> · Page {hit.citation.page ?? 'unspecified'}
        {' · Fusion score '}{hit.relevance_score.toFixed(4)}<p>{hit.excerpt}</p></article>)}
    </section>}
    <h3>Indexed clauses</h3>
    {error ? <p role="alert">{error}</p> : clauses === null ? <p role="status">Loading clauses…</p> :
      clauses.length === 0 ? <p>No indexed clauses for this version.</p> :
        clauses.map(c => <article key={c.clause_id}><strong>{c.clause_id}</strong> · Page {c.page ?? 'unspecified'}
          {c.section && ' · ' + c.section}<p>{c.text}</p></article>)}
  </section>;
}

function UploadForm({ published }: { published: (policy: PolicySummary) => void }) {
  const [job, setJob] = useState<{ id: string; version: string } | null>(null);
  const [progress, setProgress] = useState({ indexed: 0, total: 0 });
  const busy = job !== null;
  useEffect(() => {
    if (!job) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll(id: string, version: string) {
      try {
        const update = await policyIndexProgress(id, version, controller.signal);
        if (!controller.signal.aborted) setProgress(update);
      } catch {
        // The upload request reports the definitive success or error.
      }
      if (!controller.signal.aborted) timer = setTimeout(() => void poll(id, version), 1000);
    }
    void poll(job.id, job.version);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [job]);
  const [error, setError] = useState('');
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const file = data.get('file');
    if (file instanceof File) {
      const limitMiB = file.name.toLowerCase().endsWith('.pdf') ? 32 : 5;
      if (file.size > limitMiB * 1024 ** 2) {
        setError(`Selected file is ${(file.size / 1024 ** 2).toFixed(2)} MiB. The limit is ${limitMiB} MiB.`);
        return;
      }
    }
    const key = String(data.get('adminKey'));
    data.delete('adminKey');
    (form.elements.namedItem('adminKey') as HTMLInputElement).value = '';
    setProgress({ indexed: 0, total: 0 });
    setJob({ id: String(data.get('policy_id')).trim(), version: String(data.get('policy_version')).trim() });
    setError('');
    try { published(await uploadPolicy(data, key)); }
    catch (err) { setError(readable(err)); }
    finally { setJob(null); }
  }
  return <form className="register policy-panel" onSubmit={submit}>
    <h2>Upload policy</h2>
    <p>Upload synthetic policy wording. Long passages are split automatically. Uploaded versions are searchable only.</p>
    <fieldset disabled={busy} className="policy-fields">
      <label>Policy ID<input required name="policy_id" pattern="[A-Za-z0-9][A-Za-z0-9._\-]*" maxLength={64} /></label>
      <label>Name<input required name="name" maxLength={160} /></label>
      <label>Version<input required name="policy_version" maxLength={64} /></label>
      <label>Effective from<input required name="effective_from" type="date" /></label>
      <label>Effective through<input required name="effective_through" type="date" /></label>
      <label>Policy document (TXT up to 5 MiB or text-based PDF up to 32 MiB and 12 pages)<input required type="file" accept=".txt,.pdf" name="file" /></label>
      <label>Admin key<input required type="password" name="adminKey" autoComplete="off" /></label>
      <button className="primary">Upload and index</button>
    </fieldset>
    {busy && <p role="status"><progress aria-label="Policy indexing in progress"
      value={progress.total ? progress.indexed : undefined} max={progress.total || 1} />
      {progress.total ? ` Indexed ${progress.indexed} of ${progress.total} clauses…` : ' Uploading and indexing…'}</p>}
    {error && <p role="alert">{error}</p>}
  </form>;
}

interface Props {
  policies: PolicySummary[];
  loading: boolean;
  error: string | null;
  reload: () => Promise<void>;
}

export function PoliciesPage({ policies, loading, error, reload }: Props) {
  const [selected, setSelected] = useState<PolicySummary | null>(null);
  const [upload, setUpload] = useState(false);
  const [message, setMessage] = useState('');
  return <div className="canvas policies">
    <div className="title-row"><h1>Policies</h1>
      <button className="primary" aria-expanded={upload} onClick={() => setUpload(!upload)}>
        {upload ? 'Close upload form' : 'Upload policy'}
      </button>
    </div>
    {upload && <UploadForm published={policy => {
      setSelected(policy); setUpload(false); setMessage('Indexing complete. ' + policy.clauses.length + ' clauses indexed.');
      void reload();
    }} />}
    {message && <p role="status">{message}</p>}
    {error && <p role="alert">{error} <button className="link" onClick={() => void reload()}>Retry</button></p>}
    {loading && <p role="status">Loading policies…</p>}
    <section className="register table-scroll"><table aria-label="Policy catalog">
      <thead><tr>{['Name', 'Version', 'Effective from', 'Effective through', 'Clauses', 'Status'].map(label =>
        <th key={label}>{label}</th>)}</tr></thead>
      <tbody>{policies.map(p => <tr key={p.policy_id + '/' + p.policy_version}>
        <td><button className="link" onClick={() => setSelected(p)}>{p.title}</button></td>
        <td>{p.policy_version}</td><td>{p.effective_from ?? 'Unverified'}</td><td>{p.effective_through ?? 'Unverified'}</td>
        <td>{p.clauses.length}</td><td>{p.status}</td>
      </tr>)}</tbody>
    </table></section>
    {selected && <PolicyDetail key={selected.policy_id + '/' + selected.policy_version} policy={selected} />}
  </div>;
}
