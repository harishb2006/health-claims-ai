// Shows the policy clauses behind a decision. Each one opens to show its source text.
import type { PolicyCitation } from '../types/claims.ts';

interface CitationListProps {
  citations: PolicyCitation[] | null;
}

export function CitationList({ citations }: CitationListProps) {
  const items = citations ?? [];

  return (
    <section
      aria-labelledby="citations-heading"
      className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="citations-heading" className="text-sm font-semibold text-slate-900">
          Verified Policy Citations
        </h3>
        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
          {items.length} verified
        </span>
      </div>

      {items.length === 0 ? (
        <p className="mt-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
          No verified policy citations are available (policy scope unresolved or unverified).
        </p>
      ) : (
        <ul className="mt-3 space-y-2">
          {items.map((citation) => (
            <li
              key={`${citation.policy_id}-${citation.policy_version}-${citation.clause_id}`}
              className="rounded-lg border border-slate-200 bg-slate-50/70"
            >
              <details className="group p-3">
                <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-2 text-xs font-semibold text-slate-900">
                  <span>
                    {citation.policy_id} ({citation.policy_version}) · Clause {citation.clause_id}
                    {citation.page ? ` · p. ${citation.page}` : ''}
                  </span>
                  <span className="text-teal-700 group-open:hidden">Show source text</span>
                  <span className="hidden text-teal-700 group-open:inline">Hide source text</span>
                </summary>
                <blockquote className="mt-2 border-l-2 border-teal-600 pl-3 text-xs leading-relaxed text-slate-700">
                  {citation.excerpt ?? `Located on page ${citation.page ?? 'unknown'}.`}
                </blockquote>
              </details>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
