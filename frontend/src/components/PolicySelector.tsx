import type { PolicySummary } from '../types/claims.ts';

interface PolicySelectorProps {
  policies: PolicySummary[];
  policyId: string;
  policyVersion: string;
  onPolicyChange: (policyId: string) => void;
  onVersionChange: (version: string) => void;
}

export function PolicySelector({
  policies,
  policyId,
  policyVersion,
  onPolicyChange,
  onVersionChange,
}: PolicySelectorProps) {
  const selected = policies.find((p) => p.policy_id === policyId);

  return (
    <section
      aria-labelledby="policy-selector-heading"
      className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="policy-selector-heading" className="text-sm font-semibold text-slate-900">
          Policy &amp; Source Scope
        </h2>
        {selected && (
          <span
            className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-medium ${
              selected.source_type === 'public_policy'
                ? 'border-indigo-200 bg-indigo-50 text-indigo-700'
                : 'border-teal-200 bg-teal-50 text-teal-800'
            }`}
          >
            {selected.source_type === 'public_policy' ? 'Public Statutory Excerpt' : 'Synthetic Policy'}
          </span>
        )}
      </div>

      <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="policy_id" className="block text-xs font-medium text-slate-700">
            Policy Identifier
          </label>
          <select
            id="policy_id"
            value={policyId}
            onChange={(e) => onPolicyChange(e.target.value)}
            className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
          >
            <option value="">Unresolved / Let intake decide</option>
            {policies.map((p) => (
              <option key={`${p.policy_id}-${p.policy_version}`} value={p.policy_id}>
                {p.policy_id} ({p.policy_version}) — {p.source_type === 'public_policy' ? 'Public' : 'Synthetic'}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="policy_version" className="block text-xs font-medium text-slate-700">
            Explicit Version (optional)
          </label>
          <input
            id="policy_version"
            type="text"
            value={policyVersion}
            onChange={(e) => onVersionChange(e.target.value)}
            placeholder={selected ? `Auto-match (${selected.policy_version})` : 'e.g. 2026.1'}
            className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
          />
        </div>
      </div>

      {selected && (
        <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-slate-900">{selected.title}</span>
            {selected.effective_from && selected.effective_through && (
              <span className="text-slate-500">
                Term: {selected.effective_from} to {selected.effective_through}
              </span>
            )}
          </div>
          {selected.provenance && <p className="mt-1 text-slate-600">{selected.provenance}</p>}
          {selected.usage && <p className="mt-1 text-slate-600">{selected.usage}</p>}
          {selected.url && (
            <p className="mt-1 break-all">
              Source:{' '}
              <a
                href={selected.url}
                target="_blank"
                rel="noreferrer"
                className="font-medium text-teal-700 underline hover:text-teal-800"
              >
                {selected.url}
              </a>
            </p>
          )}
          {selected.unsupported_notes.length > 0 && (
            <div className="mt-2 rounded border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-amber-900">
              <span className="font-semibold">Scope limitation:</span>{' '}
              {selected.unsupported_notes.join(' · ')}
            </div>
          )}

          <details className="mt-2">
            <summary className="cursor-pointer font-medium text-teal-800 hover:underline">
              Inspect binding policy clauses ({selected.clauses.length})
            </summary>
            <ul className="mt-2 space-y-1.5 border-t border-slate-200 pt-2">
              {selected.clauses.map((clause) => (
                <li key={clause.clause_id} className="rounded bg-white p-2 border border-slate-200">
                  <div className="font-semibold text-slate-900">
                    {clause.clause_id}
                    {clause.section ? ` · ${clause.section}` : ''}
                  </div>
                  <p className="mt-0.5 text-slate-700">{clause.text}</p>
                </li>
              ))}
            </ul>
          </details>
        </div>
      )}
    </section>
  );
}
