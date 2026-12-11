import { formatMoney, resolvePolicySourceLabel } from '../services/format.ts';
import type { AdjudicationResponse, Decision, PolicySummary } from '../types/claims.ts';
import { CitationList } from './CitationList.tsx';

interface DecisionDashboardProps {
  result: AdjudicationResponse | null;
  submitting: boolean;
  error: string | null;
  policies: PolicySummary[];
  submittedPolicyId: string | null;
  submittedPolicyVersion: string | null;
}

const DECISION_STYLES: Record<Decision, { badge: string; border: string; summary: string }> = {
  Approve: {
    badge: 'bg-emerald-100 text-emerald-900 border-emerald-300',
    border: 'border-emerald-200',
    summary: 'Full billed amount verified payable under policy terms.',
  },
  'Partially Approve': {
    badge: 'bg-amber-100 text-amber-900 border-amber-300',
    border: 'border-amber-200',
    summary: 'Payable amount reduced by deterministic deductible, copay, or limits.',
  },
  Reject: {
    badge: 'bg-rose-100 text-rose-900 border-rose-300',
    border: 'border-rose-200',
    summary: 'Verified disqualifier or limits reduce payable amount to zero.',
  },
  'Needs More Information': {
    badge: 'bg-sky-100 text-sky-900 border-sky-300',
    border: 'border-sky-200',
    summary: 'Decision deferred pending missing, conflicting, or unverified evidence.',
  },
};

const SOURCE_BADGE: Record<'synthetic' | 'public' | 'unresolved', string> = {
  synthetic: 'bg-teal-50 text-teal-800 border-teal-200',
  public: 'bg-indigo-50 text-indigo-800 border-indigo-200',
  unresolved: 'bg-slate-100 text-slate-700 border-slate-200',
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
}: DecisionDashboardProps) {
  if (submitting) {
    return (
      <section
        role="status"
        aria-live="polite"
        className="flex min-h-[340px] flex-col items-center justify-center rounded-xl border border-slate-200 bg-white p-8 text-center shadow-xs"
      >
        <div
          aria-hidden="true"
          className="h-9 w-9 animate-spin rounded-full border-2 border-slate-200 border-t-teal-700"
        />
        <h2 className="mt-4 text-sm font-semibold text-slate-900">Running Claim Adjudication</h2>
        <p className="mt-1 max-w-md text-xs text-slate-600">
          Executing document extraction, entity validation, policy retrieval, deterministic rules,
          explanation, and verification against the FastAPI backend.
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section
        role="alert"
        className="rounded-xl border border-rose-300 bg-rose-50 p-5 text-rose-950 shadow-xs"
      >
        <h2 className="text-sm font-semibold">Adjudication Request Failed</h2>
        <p className="mt-1 text-xs leading-relaxed text-rose-900">{error}</p>
        <p className="mt-2 text-[11px] text-rose-700">
          No fallback decision was fabricated. Verify the FastAPI server and provider configuration, then retry.
        </p>
      </section>
    );
  }

  if (!result) {
    return (
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">Adjudication Decision Dashboard</h2>
        <p className="mt-1 text-xs leading-relaxed text-slate-600">
          Select a synthetic demo sample on the left or submit structured fields, clinical narrative,
          and supporting documents to inspect a verified adjudication response.
        </p>

        <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          {(['Approve', 'Partially Approve', 'Reject', 'Needs More Information'] as const).map((outcome) => (
            <div key={outcome} className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
              <span
                className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-semibold ${DECISION_STYLES[outcome].badge}`}
              >
                {outcome}
              </span>
              <p className="mt-1.5 text-xs text-slate-600">{DECISION_STYLES[outcome].summary}</p>
            </div>
          ))}
        </div>
      </section>
    );
  }

  const style = DECISION_STYLES[result.decision];
  const citedPolicy = result.policy_citations?.[0];
  const sourceMeta = resolvePolicySourceLabel(
    policies,
    citedPolicy?.policy_id ?? submittedPolicyId,
    citedPolicy?.policy_version ?? submittedPolicyVersion,
  );
  const claimed = formatMoney(result.claimed_amount, result.currency);
  const approved = formatMoney(result.approved_amount, result.currency);
  const confidencePct =
    result.confidence_score !== null ? Math.round(result.confidence_score * 100) : null;

  return (
    <div className="space-y-4">
      <section
        aria-labelledby="decision-summary-heading"
        className={`rounded-xl border bg-white p-5 shadow-xs ${style.border}`}
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`inline-flex rounded-full border px-3 py-1 text-xs font-bold ${style.badge}`}
              >
                {result.decision}
              </span>
              <span
                className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-medium ${SOURCE_BADGE[sourceMeta.kind]}`}
              >
                {sourceMeta.label}
              </span>
              {result.review_required && (
                <span className="inline-flex rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
                  Human Review Required
                </span>
              )}
            </div>
            <h2 id="decision-summary-heading" className="mt-2.5 text-base font-semibold text-slate-900">
              Claim {result.claim_id}
            </h2>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
            <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
              Claimed Amount
            </div>
            <div className="mt-1 text-lg font-bold tabular-nums text-slate-900">
              {claimed.isUnknown ? 'Not Specified' : claimed.text}
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
            <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
              Approved / Payable Amount
            </div>
            <div
              className={`mt-1 text-lg font-bold tabular-nums ${
                approved.isUnknown
                  ? 'text-sky-800'
                  : approved.isZero
                    ? 'text-rose-800'
                    : 'text-emerald-800'
              }`}
            >
              {approved.text}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-600">
              {approved.isUnknown
                ? 'Payable amount cannot be determined until missing/conflicting facts are resolved.'
                : approved.isZero
                  ? 'Verified zero payable under deterministic policy rules.'
                  : 'Calculated deterministically in Python.'}
            </div>
          </div>
        </div>

        <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50/60 p-3.5">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
            Decision Reasoning
          </h3>
          <p className="mt-1.5 text-sm leading-relaxed text-slate-800">{result.reasoning}</p>
        </div>
      </section>

      {result.missing_information && result.missing_information.length > 0 && (
        <section
          aria-labelledby="missing-info-heading"
          className="rounded-xl border border-sky-200 bg-sky-50/70 p-4 shadow-xs"
        >
          <h3 id="missing-info-heading" className="text-sm font-semibold text-sky-950">
            Missing or Unresolved Information ({result.missing_information.length})
          </h3>
          <ul className="mt-2 space-y-1.5">
            {result.missing_information.map((item) => (
              <li key={`${item.field}-${item.reason}`} className="rounded-lg bg-white/90 px-3 py-2 text-xs text-slate-800 border border-sky-200">
                <span className="font-semibold text-sky-950">{item.field}:</span> {item.reason}
              </li>
            ))}
          </ul>
        </section>
      )}

      {result.fraud_signals && result.fraud_signals.length > 0 && (
        <section
          aria-labelledby="fraud-signals-heading"
          className="rounded-xl border border-amber-300 bg-amber-50/80 p-4 shadow-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 id="fraud-signals-heading" className="text-sm font-semibold text-amber-950">
              Review &amp; Anomaly Signals ({result.fraud_signals.length})
            </h3>
            <span className="text-[11px] font-medium text-amber-900">
              Review signal only — not proof of fraud
            </span>
          </div>
          <ul className="mt-2 space-y-1.5">
            {result.fraud_signals.map((signal) => (
              <li key={signal.code} className="rounded-lg border border-amber-200 bg-white px-3 py-2 text-xs text-slate-800">
                <div className="font-semibold text-amber-950">{signal.code}</div>
                <p className="mt-0.5 text-slate-700">{signal.description}</p>
                {signal.evidence_ids && signal.evidence_ids.length > 0 && (
                  <p className="mt-1 text-[11px] text-slate-500">
                    Evidence refs: {signal.evidence_ids.join(', ')}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {result.financial_breakdown && (
        <section
          aria-labelledby="breakdown-heading"
          className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
        >
          <h3 id="breakdown-heading" className="text-sm font-semibold text-slate-900">
            Financial Breakdown
          </h3>
          <dl className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
            <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3">
              <dt className="text-[11px] text-slate-500">Deductible</dt>
              <dd className="mt-0.5 text-sm font-semibold tabular-nums text-slate-900">
                {formatMoney(result.financial_breakdown.deductible_amount, result.currency).text}
              </dd>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3">
              <dt className="text-[11px] text-slate-500">Co-pay</dt>
              <dd className="mt-0.5 text-sm font-semibold tabular-nums text-slate-900">
                {formatMoney(result.financial_breakdown.copay_amount, result.currency).text}
              </dd>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3">
              <dt className="text-[11px] text-slate-500">Excluded</dt>
              <dd className="mt-0.5 text-sm font-semibold tabular-nums text-slate-900">
                {formatMoney(result.financial_breakdown.excluded_amount, result.currency).text}
              </dd>
            </div>
          </dl>
        </section>
      )}

      <section
        aria-labelledby="confidence-heading"
        className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 id="confidence-heading" className="text-sm font-semibold text-slate-900">
              Confidence Heuristic
            </h3>
            <p className="text-[11px] text-slate-500">
              Deterministic heuristic score (not a calibrated probability)
            </p>
          </div>
          <span className="text-base font-bold tabular-nums text-slate-900">
            {result.confidence_score !== null ? `${result.confidence_score.toFixed(2)} (${confidencePct}%)` : 'N/A'}
          </span>
        </div>

        {confidencePct !== null && (
          <div className="mt-2.5 h-2 w-full overflow-hidden rounded-full bg-slate-100" aria-hidden="true">
            <div
              className="h-full rounded-full bg-teal-600 transition-all"
              style={{ width: `${confidencePct}%` }}
            />
          </div>
        )}
        <p className="mt-2.5 break-words text-xs leading-relaxed text-slate-700">
          {result.confidence_basis}
        </p>
      </section>

      <CitationList citations={result.policy_citations} />

      {((result.rule_results && result.rule_results.length > 0) ||
        (result.evidence && result.evidence.length > 0)) && (
        <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs space-y-3">
          {result.rule_results && result.rule_results.length > 0 && (
            <details>
              <summary className="cursor-pointer text-sm font-semibold text-slate-900 hover:text-teal-800">
                Deterministic Rule Evaluations ({result.rule_results.length})
              </summary>
              <ul className="mt-2.5 space-y-2 border-t border-slate-200 pt-2.5">
                {result.rule_results.map((rule) => (
                  <li
                    key={rule.rule_id}
                    className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">{rule.rule_id}</span>
                      <span
                        className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-medium uppercase ${
                          RULE_BADGE[rule.result] ?? 'bg-slate-100 text-slate-700 border-slate-200'
                        }`}
                      >
                        {rule.result}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-700">{rule.explanation}</p>
                  </li>
                ))}
              </ul>
            </details>
          )}

          {result.evidence && result.evidence.length > 0 && (
            <details>
              <summary className="cursor-pointer text-sm font-semibold text-slate-900 hover:text-teal-800">
                Retrieved Policy &amp; Advisory Evidence ({result.evidence.length})
              </summary>
              <ul className="mt-2.5 space-y-2 border-t border-slate-200 pt-2.5">
                {result.evidence.map((ev) => (
                  <li
                    key={ev.evidence_id}
                    className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 text-xs"
                  >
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
        </section>
      )}
    </div>
  );
}
