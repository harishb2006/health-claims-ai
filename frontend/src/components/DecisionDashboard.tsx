import { computeMemberShare, formatMoney, resolvePolicySourceLabel } from '../services/format.ts';
import type { AdjudicationResponse, Decision, PolicySummary } from '../types/claims.ts';
import { CitationList } from './CitationList.tsx';

interface DecisionDashboardProps {
  result: AdjudicationResponse | null;
  submitting: boolean;
  error: string | null;
  policies: PolicySummary[];
  submittedPolicyId: string | null;
  submittedPolicyVersion: string | null;
  onBack?: () => void;
  onNewClaim?: () => void;
}

const CLARIFICATION_LABELS: Record<string, string> = {
  final_bill: 'Final bill', service_confirmation: 'Service confirmation', policy_id: 'Applicable policy',
};

const DECISION_BADGE: Record<Decision, string> = {
  Approve: 'border-emerald-400 bg-emerald-50 text-emerald-800',
  'Partially Approve': 'border-amber-400 bg-amber-50 text-amber-800',
  Reject: 'border-rose-400 bg-rose-50 text-rose-800',
  'Needs More Information': 'border-sky-400 bg-sky-50 text-sky-800',
};

const SOURCE_BADGE: Record<'synthetic' | 'public' | 'unresolved', string> = {
  synthetic: 'border-teal-200 bg-teal-50 text-teal-800',
  public: 'border-indigo-200 bg-indigo-50 text-indigo-800',
  unresolved: 'border-slate-200 bg-slate-100 text-slate-700',
};

const RULE_BADGE: Record<string, string> = {
  pass: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  fail: 'bg-rose-50 text-rose-800 border-rose-200',
  unknown: 'bg-amber-50 text-amber-800 border-amber-200',
};

export function DecisionDashboard({
  result,
  submitting,
  error,
  policies,
  submittedPolicyId,
  submittedPolicyVersion,
  onBack,
  onNewClaim,
}: DecisionDashboardProps) {
  if (submitting) {
    return (
      <section
        role="status"
        aria-live="polite"
        className="flex min-h-[320px] flex-col items-center justify-center rounded-xl border border-slate-200 bg-white p-8 text-center"
      >
        <div
          aria-hidden="true"
          className="h-9 w-9 animate-spin rounded-full border-2 border-slate-200 border-t-blue-600"
        />
        <h2 className="mt-4 text-sm font-semibold text-slate-900">Running Claim Adjudication</h2>
        <p className="mt-1 max-w-md text-xs text-slate-600">
          Executing document extraction, entity validation, policy rules, explanation, and verification.
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section role="alert" className="rounded-xl border border-rose-300 bg-rose-50 p-5 text-rose-950">
        <h2 className="text-sm font-semibold">Adjudication Request Failed</h2>
        <p className="mt-1 text-xs leading-relaxed text-rose-900">{error}</p>
      </section>
    );
  }

  if (!result) {
    return null;
  }

  const citedPolicy = result.policy_citations?.[0];
  const sourceMeta = resolvePolicySourceLabel(
    policies,
    citedPolicy?.policy_id ?? submittedPolicyId,
    citedPolicy?.policy_version ?? submittedPolicyVersion,
  );
  const claimed = formatMoney(result.claimed_amount, result.currency);
  const insurerPaid = formatMoney(result.approved_amount, result.currency);
  const claimantPaid = computeMemberShare(result.claimed_amount, result.approved_amount, result.currency);
  const confidencePct = result.confidence_score !== null ? Math.round(result.confidence_score * 100) : null;

  return (
    <div className="space-y-3">
      <section
        aria-labelledby="decision-summary-heading"
        className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Adjudication Summary Output
            </p>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <h2 id="decision-summary-heading" className="text-sm font-bold uppercase tracking-wide text-slate-900">
                Final Adjudication Decision · {result.claim_id}
              </h2>
              <span
                className={`inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${SOURCE_BADGE[sourceMeta.kind]}`}
              >
                {sourceMeta.label}
              </span>
              {result.review_required && (
                <span className="inline-flex rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold text-amber-900">
                  Human Review Required
                </span>
              )}
            </div>
          </div>

          <span
            className={`inline-flex rounded border px-3 py-1 text-xs font-bold uppercase tracking-wide ${DECISION_BADGE[result.decision]}`}
          >
            {result.decision}
          </span>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
            <div className="text-xs font-medium text-slate-600">Total Claim Amount</div>
            <div className="mt-1.5 text-xl font-bold tabular-nums text-slate-900">
              {claimed.isUnknown ? 'Not Specified' : claimed.text}
            </div>
          </div>

          <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-4">
            <div className="text-xs font-medium text-emerald-800">Amount Paid by Insurer</div>
            <div
              className={`mt-1.5 text-xl font-bold tabular-nums ${
                insurerPaid.isUnknown
                  ? 'text-sky-800'
                  : insurerPaid.isZero
                    ? 'text-rose-700'
                    : 'text-emerald-700'
              }`}
            >
              {insurerPaid.text}
            </div>
            <p className="mt-1 text-[11px] text-slate-600">
              {insurerPaid.isUnknown
                ? 'Payable amount undetermined until missing facts are resolved.'
                : insurerPaid.isZero
                  ? 'Verified zero payable under policy rules.'
                  : 'Deterministic rule calculation.'}
            </p>
          </div>

          <div className="rounded-lg border border-sky-200 bg-sky-50/60 p-4">
            <div className="text-xs font-medium text-sky-900">Amount Paid by Claimant</div>
            <div className="mt-1.5 text-xl font-bold tabular-nums text-blue-700">
              {claimantPaid.text}
            </div>
            <p className="mt-1 text-[11px] text-slate-600">
              {claimantPaid.isUnknown
                ? 'Undetermined until claim total and insurer payable resolve.'
                : 'Deductible, co-pay, caps, or non-covered share.'}
            </p>
          </div>
        </div>
      </section>

      <details open className="rounded-xl border border-slate-200 bg-white px-5 py-3.5 shadow-xs">
        <summary className="cursor-pointer text-xs font-bold uppercase tracking-wide text-slate-800">
          Reasoning for Decision
        </summary>
        <div className="mt-3 rounded-lg border border-sky-300 bg-sky-50/20 p-3.5 font-mono text-xs leading-relaxed text-slate-800">
          {result.reasoning}
        </div>
      </details>

      <details
        open={Boolean(result.rule_results && result.rule_results.length > 0)}
        className="rounded-xl border border-slate-200 bg-white px-5 py-3.5 shadow-xs"
      >
        <summary className="cursor-pointer text-xs font-bold uppercase tracking-wide text-slate-800">
          Approval Result &amp; Rule Checks ({result.rule_results?.length ?? 0})
        </summary>
        {!result.rule_results || result.rule_results.length === 0 ? (
          <p className="mt-2 text-xs text-slate-500">No deterministic policy rules evaluated (unresolved scope).</p>
        ) : (
          <ul className="mt-3 space-y-2">
            {result.rule_results.map((rule) => (
              <li
                key={rule.rule_id}
                className="flex flex-wrap items-start justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50/60 p-3 text-xs"
              >
                <div className="min-w-0 flex-1">
                  <span className="font-semibold text-slate-900">{rule.rule_id}</span>
                  <p className="mt-0.5 text-slate-700">{rule.explanation}</p>
                </div>
                <span
                  className={`inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase ${
                    RULE_BADGE[rule.result] ?? 'bg-slate-100 text-slate-700 border-slate-200'
                  }`}
                >
                  {rule.result}
                </span>
              </li>
            ))}
          </ul>
        )}
      </details>

      {result.missing_information && result.missing_information.length > 0 && (
        <details open className="rounded-xl border border-sky-200 bg-sky-50/50 px-5 py-3.5 shadow-xs">
          <summary className="cursor-pointer text-xs font-bold uppercase tracking-wide text-sky-950">
            Missing or Unresolved Information ({result.missing_information.length})
          </summary>
          <ul className="mt-2.5 space-y-1.5">
            {result.missing_information.map((item) => (
              <li
                key={`${item.field}-${item.reason}`}
                className="rounded-lg border border-sky-200 bg-white px-3 py-2 text-xs text-slate-800"
              >
                <span className="font-semibold text-sky-950">{CLARIFICATION_LABELS[item.field] ?? item.field.replaceAll('_', ' ')}:</span> {item.reason}
              </li>
            ))}
          </ul>
        </details>
      )}

      {result.fraud_signals && result.fraud_signals.length > 0 && (
        <details open className="rounded-xl border border-slate-800 bg-[#191b20] px-5 py-3.5 text-slate-100 shadow-xs">
          <summary className="cursor-pointer text-xs font-bold uppercase tracking-wide text-amber-300">
            Review &amp; Anomaly Signals ({result.fraud_signals.length}) — Not Proof of Fraud
          </summary>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-700 text-[11px] uppercase text-slate-400">
                  <th className="py-2 pr-3">Flag</th>
                  <th className="py-2 pr-3">Signal Code</th>
                  <th className="py-2 pr-3">Explanation</th>
                  <th className="py-2">Evidence</th>
                </tr>
              </thead>
              <tbody>
                {result.fraud_signals.map((signal) => (
                  <tr key={signal.code} className="border-b border-slate-800/80 last:border-b-0">
                    <td className="py-2.5 pr-3">
                      <span className="rounded bg-amber-600/30 px-2 py-0.5 text-[11px] font-semibold text-amber-300">
                        REVIEW
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-slate-200">{signal.code}</td>
                    <td className="py-2.5 pr-3 text-slate-300">{signal.description}</td>
                    <td className="py-2.5 font-mono text-slate-400">
                      {signal.evidence_ids?.join(', ') || '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}

      {result.financial_breakdown && (
        <details open className="rounded-xl border border-slate-200 bg-white px-5 py-3.5 shadow-xs">
          <summary className="cursor-pointer text-xs font-bold uppercase tracking-wide text-slate-800">
            Insurance Payment Breakdown
          </summary>
          <dl className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
            <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
              <dt className="text-[11px] text-slate-500">Deductible</dt>
              <dd className="mt-0.5 text-sm font-semibold tabular-nums text-slate-900">
                {formatMoney(result.financial_breakdown.deductible_amount, result.currency).text}
              </dd>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
              <dt className="text-[11px] text-slate-500">Co-pay</dt>
              <dd className="mt-0.5 text-sm font-semibold tabular-nums text-slate-900">
                {formatMoney(result.financial_breakdown.copay_amount, result.currency).text}
              </dd>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
              <dt className="text-[11px] text-slate-500">Excluded</dt>
              <dd className="mt-0.5 text-sm font-semibold tabular-nums text-slate-900">
                {formatMoney(result.financial_breakdown.excluded_amount, result.currency).text}
              </dd>
            </div>
          </dl>
        </details>
      )}

      <details open className="rounded-xl border border-slate-200 bg-white px-5 py-3.5 shadow-xs">
        <summary className="cursor-pointer text-xs font-bold uppercase tracking-wide text-slate-800">
          Confidence Heuristic ({confidencePct !== null ? `${confidencePct}%` : 'N/A'})
        </summary>
        <div className="mt-3 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-slate-600">
              Deterministic heuristic score (not a calibrated probability)
            </span>
            <span className="font-bold tabular-nums text-slate-900">
              {result.confidence_score !== null ? `${result.confidence_score.toFixed(2)} (${confidencePct}%)` : 'N/A'}
            </span>
          </div>
          {confidencePct !== null && (
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100" aria-hidden="true">
              <div className="h-full rounded-full bg-emerald-600" style={{ width: `${confidencePct}%` }} />
            </div>
          )}
          <p className="break-words text-xs leading-relaxed text-slate-700">{result.confidence_basis}</p>
        </div>
      </details>

      <CitationList citations={result.policy_citations} />

      {result.evidence && result.evidence.length > 0 && (
        <details className="rounded-xl border border-slate-200 bg-white px-5 py-3.5 shadow-xs">
          <summary className="cursor-pointer text-xs font-bold uppercase tracking-wide text-slate-800">
            Retrieved Policy &amp; Advisory Evidence ({result.evidence.length})
          </summary>
          <ul className="mt-3 space-y-2">
            {result.evidence.map((ev) => (
              <li key={ev.evidence_id} className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                  <span className="font-semibold text-slate-800">{ev.source_document_id}</span>
                  {ev.relevance_score !== null && ev.relevance_score !== undefined && (
                    <span className="tabular-nums">RRF score: {ev.relevance_score.toFixed(4)}</span>
                  )}
                </div>
                <p className="mt-1 text-slate-700">{ev.excerpt}</p>
              </li>
            ))}
          </ul>
        </details>
      )}

      {(onBack || onNewClaim) && (
        <div className="flex flex-wrap justify-end gap-2 pt-2">
          {onBack && (
            <button
              type="button"
              onClick={onBack}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              ← Back to Claims
            </button>
          )}
          {onNewClaim && (
            <button
              type="button"
              onClick={onNewClaim}
              className="rounded-lg border border-emerald-500 bg-white px-4 py-2 text-xs font-semibold text-emerald-700 hover:bg-emerald-50"
            >
              ↻ New Claim Evaluation
            </button>
          )}
        </div>
      )}
    </div>
  );
}
