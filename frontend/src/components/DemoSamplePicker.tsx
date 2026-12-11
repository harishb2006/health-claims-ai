import type { DemoClaimSample } from '../types/claims.ts';

interface DemoSamplePickerProps {
  samples: DemoClaimSample[];
  selectedSampleId: string;
  loading: boolean;
  onSelect: (sample: DemoClaimSample) => void;
}

const OUTCOME_PILL: Record<string, string> = {
  Approve: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  'Partially Approve': 'bg-amber-50 text-amber-800 border-amber-200',
  Reject: 'bg-rose-50 text-rose-700 border-rose-200',
  'Needs More Information': 'bg-sky-50 text-sky-700 border-sky-200',
};

export function DemoSamplePicker({
  samples,
  selectedSampleId,
  loading,
  onSelect,
}: DemoSamplePickerProps) {
  return (
    <section
      aria-labelledby="demo-samples-heading"
      className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 id="demo-samples-heading" className="text-sm font-semibold text-slate-900">
            Synthetic Demo Samples
          </h2>
          <p className="text-xs text-slate-500">
            Load a sample claim into the form, then run real backend adjudication.
          </p>
        </div>
        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
          {samples.length} fixtures
        </span>
      </div>

      {loading ? (
        <p className="mt-3 text-xs text-slate-500">Loading sample catalog…</p>
      ) : samples.length === 0 ? (
        <p className="mt-3 text-xs text-slate-500">No demo samples loaded from backend.</p>
      ) : (
        <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
          {samples.map((sample) => {
            const active = sample.sample_id === selectedSampleId;
            return (
              <button
                key={sample.sample_id}
                type="button"
                onClick={() => onSelect(sample)}
                aria-pressed={active}
                className={`flex flex-col items-start gap-1 rounded-lg border p-2.5 text-left transition ${
                  active
                    ? 'border-teal-600 bg-teal-50/50 ring-1 ring-teal-600'
                    : 'border-slate-200 bg-slate-50/40 hover:border-slate-300 hover:bg-slate-50'
                }`}
              >
                <span
                  className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                    OUTCOME_PILL[sample.expected_decision] ?? 'bg-slate-100 text-slate-700 border-slate-200'
                  }`}
                >
                  {sample.expected_decision}
                </span>
                <span className="text-xs font-semibold text-slate-900">{sample.title}</span>
                <span className="line-clamp-2 text-[11px] leading-snug text-slate-600">
                  {sample.description}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}
