import { formatMoney } from '../services/format.ts';
import type { AdjudicationResponse } from '../types/claims.ts';
import { CitationList } from './CitationList.tsx';

export function DecisionPanel({ result }: { result: AdjudicationResponse }) {
  const b = result.financial_breakdown;
  const money = (amount: string | null | undefined) => formatMoney(amount, result.currency);
  const rows: [string, string | null | undefined][] = [
    ['Claimed', result.claimed_amount],
    ['Non-medical items removed', b?.excluded_amount],
    ['Deductible', b?.deductible_amount],
    ['Co-pay', b?.copay_amount],
    ['Per-claim limit reduction', b?.per_claim_cap_reduction],
    ['Annual limit reduction', b?.annual_cap_reduction],
    ['Approved', result.approved_amount],
  ];
  const missing = result.missing_information ?? [];
  const signals = result.fraud_signals ?? [];
  const confidence = result.confidence_score;

  return (
    <div className="stack">
      <section className="card">
        <h3>Reasoning</h3>
        <p>{result.reasoning}</p>
      </section>

      {missing.length > 0 && (
        <section className="card card-info">
          <h3>Information needed</h3>
          <ul>{missing.map((item) => <li key={item.field}>{item.reason}</li>)}</ul>
        </section>
      )}

      {signals.length > 0 && (
        <section className="card card-warn">
          <h3>Flagged for manual review</h3>
          <ul>{signals.map((signal) => <li key={signal.code + signal.description}>{signal.description}</li>)}</ul>
          <p className="muted">A signal is not proof of fraud and does not reject a claim.</p>
        </section>
      )}

      <div className="two-col">
        <section className="card">
          <h3>Amount breakdown</h3>
          {b ? (
            <dl className="breakdown">
              {rows.map(([label, amount]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>{money(amount)}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p>Approved amount: <strong>{money(result.approved_amount)}</strong></p>
          )}
        </section>
        <section className="card">
          <h3>Confidence</h3>
          <p className="score">{confidence === null ? '—' : `${Math.round(confidence * 100)}%`}</p>
          <p className="muted">{result.confidence_basis}</p>
        </section>
      </div>

      <CitationList citations={result.policy_citations} />
    </div>
  );
}
