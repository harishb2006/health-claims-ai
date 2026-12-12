// The small coloured label for a claim's decision or processing state.
import type { Decision } from '../types/claims.ts';

const STYLE: Record<Decision, string> = {
  Approve: 's0',
  'Partially Approve': 's1',
  Reject: 's2',
  'Needs More Information': 's3',
};

interface Props {
  decision: Decision | null | undefined;
  status: 'pending' | 'processing' | 'completed' | 'failed';
}

export function DecisionBadge({ decision, status }: Props) {
  if (status === 'failed') return <span className="status s-fail">Processing failed</span>;
  if (!decision) return <span className="status s-proc">Evaluation in progress</span>;
  return <span className={`status ${STYLE[decision]}`}>{decision}</span>;
}
