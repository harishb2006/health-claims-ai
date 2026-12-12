// What each AI agent says it did, in its own words. Display only: it never changes the decision.
import type { ModuleResult } from '../types/claims.ts';

export function AiExplanations({ modules }: { modules: ModuleResult[] }) {
  const explained = modules.filter((m) => m.ai_explanation);
  if (explained.length === 0) return null;

  return (
    <section className="card">
      <h3>AI explanation</h3>
      {explained.map((m) => (
        <p key={m.module_id}><strong>{m.name}:</strong> {m.ai_explanation}</p>
      ))}
      <p className="muted">Written by the AI agents. It does not change the decision or the amount.</p>
    </section>
  );
}
