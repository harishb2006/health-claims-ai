import { ClaimForm } from '../components/ClaimForm.tsx';
import { DecisionDashboard } from '../components/DecisionDashboard.tsx';
import { DemoSamplePicker } from '../components/DemoSamplePicker.tsx';
import { useAdjudication } from '../hooks/useAdjudication.ts';

export function AdjudicationPage() {
  const {
    apiStatus,
    catalogLoading,
    catalogError,
    syntheticNotice,
    policies,
    demoSamples,
    selectedSampleId,
    form,
    documents,
    uploadError,
    submitting,
    submitError,
    result,
    submittedPolicyId,
    submittedPolicyVersion,
    loadCatalog,
    updateField,
    selectDemoSample,
    addFiles,
    removeFile,
    previewDocumentExtraction,
    submitClaim,
    resetForm,
  } = useAdjudication();

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-6">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-lg font-bold tracking-tight text-slate-900 sm:text-xl">
                Claims AI
              </h1>
              <span className="rounded-full border border-teal-200 bg-teal-50 px-2.5 py-0.5 text-[11px] font-semibold text-teal-800">
                Synthetic Demo Only
              </span>
            </div>
            <p className="mt-0.5 text-xs text-slate-600">
              Policy-grounded healthcare claim adjudication with deterministic rules and verification
            </p>
          </div>

          <div className="flex items-center gap-2">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium ${
                apiStatus === 'online'
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : apiStatus === 'offline'
                    ? 'border-rose-200 bg-rose-50 text-rose-800'
                    : 'border-slate-200 bg-slate-100 text-slate-700'
              }`}
            >
              <span
                aria-hidden="true"
                className={`h-2 w-2 rounded-full ${
                  apiStatus === 'online'
                    ? 'bg-emerald-600'
                    : apiStatus === 'offline'
                      ? 'bg-rose-600'
                      : 'bg-slate-400'
                }`}
              />
              {apiStatus === 'online'
                ? 'Backend Connected'
                : apiStatus === 'offline'
                  ? 'Backend Unreachable'
                  : 'Checking Backend…'}
            </span>
          </div>
        </div>
      </header>

      <div className="border-b border-amber-200 bg-amber-50/70">
        <div className="mx-auto max-w-7xl px-4 py-2 text-xs text-amber-950 sm:px-6">
          {syntheticNotice}
        </div>
      </div>

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {catalogError && (
          <div
            role="alert"
            className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-xs text-rose-900"
          >
            <span>Could not load policies and demo fixtures from backend: {catalogError}</span>
            <button
              type="button"
              onClick={() => void loadCatalog()}
              className="rounded-md border border-rose-300 bg-white px-3 py-1 font-semibold text-rose-800 hover:bg-rose-100"
            >
              Retry Connection
            </button>
          </div>
        )}

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="min-w-0 space-y-4 lg:col-span-5">
            <DemoSamplePicker
              samples={demoSamples}
              selectedSampleId={selectedSampleId}
              loading={catalogLoading}
              onSelect={selectDemoSample}
            />

            <ClaimForm
              form={form}
              policies={policies}
              documents={documents}
              uploadError={uploadError}
              submitting={submitting}
              onFieldChange={updateField}
              onAddFiles={addFiles}
              onRemoveFile={removeFile}
              onPreviewExtract={(id) => void previewDocumentExtraction(id)}
              onSubmit={() => void submitClaim()}
              onReset={resetForm}
            />
          </div>

          <div className="min-w-0 lg:col-span-7">
            <DecisionDashboard
              result={result}
              submitting={submitting}
              error={submitError}
              policies={policies}
              submittedPolicyId={submittedPolicyId}
              submittedPolicyVersion={submittedPolicyVersion}
            />
          </div>
        </div>
      </main>
    </div>
  );
}
