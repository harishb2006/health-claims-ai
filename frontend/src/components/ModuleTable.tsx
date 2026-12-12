// The table of pipeline steps, with each step's status and result.
import type { StageProgress } from '../services/api.ts';
import { MODULE_DESCRIPTIONS, MODULE_ICON } from '../services/modules.ts';
import type { ModuleResult } from '../types/claims.ts';

const STATUS_TEXT: Record<string, string> = {
  passed: 'Passed', flagged: 'Review', failed: 'Failed', not_run: 'Not run',
  completed: 'Done', running: 'Running', pending: 'Waiting',
};

interface Props {
  steps: StageProgress[];
  modules: ModuleResult[];
  open: (moduleId: string) => void;
}

export function ModuleTable({ steps, modules, open }: Props) {
  return (
    <div className="register table-scroll">
      <table aria-label="Adjudication modules">
        <thead>
          <tr>
            <th>Status</th>
            <th>Module</th>
            <th>Description</th>
            <th>Result</th>
          </tr>
        </thead>
        <tbody>
          {steps.map((step) => {
            const found = modules.find((m) => m.module_id === step.key);
            const status = found?.status ?? step.status;
            return (
              <tr key={step.key}>
                <td>
                  <span className={`dot dot-${status}`} aria-hidden="true">{MODULE_ICON[status]}</span>{' '}
                  {STATUS_TEXT[status]}
                </td>
                <td>
                  {found ? (
                    <button type="button" className="link" onClick={() => open(step.key)}>{step.label}</button>
                  ) : (
                    step.label
                  )}
                </td>
                <td className="muted">{MODULE_DESCRIPTIONS[step.key]}</td>
                <td className="wrap">{found?.summary ?? ''}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
