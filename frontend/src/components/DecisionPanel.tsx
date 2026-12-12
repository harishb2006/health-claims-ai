// The "Decision" tab: reasoning, missing details, warnings, amounts, confidence and citations.
import { formatMoney } from '../services/format.ts';
import type { AdjudicationResponse } from '../types/claims.ts';
import { CitationList } from './CitationList.tsx';

function MissingCard({ missing }: { missing: NonNullable<AdjudicationResponse['missing_information']> }) {
  return (
    <section className="card card-info">
      <h3>Information needed</h3>
      <ul>
        {missing.map((item) => <li key={item.field}>{item.reason}</li>)}
      </ul>
    </section>
  );
}

function ReviewCard({ signals }: { signals: NonNullable<AdjudicationResponse['fraud_signals']> }) {
  return (
    <section className="card card-warn">
      <h3>Flagged for manual review</h3>
      <ul>
        {signals.map((signal) => <li key={signal.code + signal.description}>{signal.description}</li>)}
      </ul>
      <p className="muted">A signal is not proof of fraud and does not reject a claim.</p>
    </section>
  );
}

function AmountCard({ result }: { result: AdjudicationResponse }) {
  const breakdown = result.financial_breakdown;
  const money = (amount: string | null | undefined) => formatMoney(amount, result.currency);
  const rows: [string, string | null | undefined][] = [
    ['Claimed', result.claimed_amount],
    ['Non-medical items removed', breakdown?.excluded_amount],
    ['Deductible', breakdown?.deductible_amount],
    ['Co-pay', breakdown?.copay_amount],
    ['Per-claim limit reduction', breakdown?.per_claim_cap_reduction],
    ['Annual limit reduction', breakdown?.annual_cap_reduction],
    ['Approved', result.approved_amount],
  ];

  return (
    <section className="card">
      <h3>Amount breakdown</h3>
      {breakdown ? (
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
  );
}

function ConfidenceCard({ result }: { result: AdjudicationResponse }) {
  const score = result.confidence_score;
  return (
    <section className="card">
      <h3>Confidence</h3>
      <p className="score">{score === null ? '—' : `${Math.round(score * 100)}%`}</p>
      <p className="muted">{result.confidence_basis}</p>
    </section>
  );
}

export function DecisionPanel({ result }: { result: AdjudicationResponse }) {
  const missing = result.missing_information ?? [];
  const signals = result.fraud_signals ?? [];

  return (
    <div className="stack">
      <section className="card">
        <h3>Reasoning</h3>
        <p>{result.reasoning}</p>
      </section>

      {missing.length > 0 && <MissingCard missing={missing} />}
      {signals.length > 0 && <ReviewCard signals={signals} />}

      <div className="two-col">
        <AmountCard result={result} />
        <ConfidenceCard result={result} />
      </div>

      <CitationList citations={result.policy_citations} />
    </div>
  );
}
