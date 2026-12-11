import { useCallback, useEffect, useRef, useState } from 'react';
import {
  createClaim,
  checkHealth,
  extractDocument,
  fetchDemoClaims,
  fetchPolicies,
} from '../services/api.ts';
import { buildClaimIntake, claimToFormState, emptyClaimForm, validateUploadFile } from '../services/format.ts';
import type {

  ClaimFormState,
  DemoClaimSample,
  DocumentExtractionResponse,
  PolicySummary,
} from '../types/claims.ts';

export interface AttachedDocument {
  localId: string;
  file: File;
  previewUrl: string | null;
  extracting: boolean;
  extraction: DocumentExtractionResponse | null;
  extractError: string | null;
}

export function useAdjudication() {
  const [apiStatus, setApiStatus] = useState<'checking' | 'online' | 'offline'>('checking');
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [syntheticNotice, setSyntheticNotice] = useState<string>(
    'Synthetic demonstration only: no real patient data or production insurance advice.',
  );
  const [policies, setPolicies] = useState<PolicySummary[]>([]);
  const [demoSamples, setDemoSamples] = useState<DemoClaimSample[]>([]);
  const [selectedSampleId, setSelectedSampleId] = useState<string>('');

  const [form, setForm] = useState<ClaimFormState>(() => emptyClaimForm());
  const [documents, setDocuments] = useState<AttachedDocument[]>([]);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const [submittedPolicyId, setSubmittedPolicyId] = useState<string | null>(null);
  const [submittedPolicyVersion, setSubmittedPolicyVersion] = useState<string | null>(null);

  const docsRef = useRef<AttachedDocument[]>([]);

  const revokeUrls = useCallback((items: AttachedDocument[]) => {
    for (const item of items) {
      if (item.previewUrl) {
        URL.revokeObjectURL(item.previewUrl);
      }
    }
  }, []);

  useEffect(() => {
    docsRef.current = documents;
  }, [documents]);

  useEffect(() => {
    return () => revokeUrls(docsRef.current);
  }, [revokeUrls]);

  const fetchCatalogData = useCallback(async (signal?: AbortSignal) => {
    const [, policyData, demoData] = await Promise.all([
      checkHealth(signal),
      fetchPolicies(signal),
      fetchDemoClaims(signal),
    ]);
    return { policyData, demoData };
  }, []);

  const loadCatalog = useCallback(async () => {
    setCatalogLoading(true);
    setCatalogError(null);
    setApiStatus('checking');
    try {
      const { policyData, demoData } = await fetchCatalogData();
      setApiStatus('online');
      setPolicies(policyData.policies);
      setDemoSamples(demoData.samples);
      setSyntheticNotice(policyData.synthetic_only_notice || demoData.synthetic_only_notice);
    } catch (err) {
      setApiStatus('offline');
      setCatalogError(err instanceof Error ? err.message : 'Unable to reach adjudication backend.');
    } finally {
      setCatalogLoading(false);
    }
  }, [fetchCatalogData]);

  useEffect(() => {
    const controller = new AbortController();
    fetchCatalogData(controller.signal)
      .then(({ policyData, demoData }) => {
        setApiStatus('online');
        setPolicies(policyData.policies);
        setDemoSamples(demoData.samples);
        setSyntheticNotice(policyData.synthetic_only_notice || demoData.synthetic_only_notice);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        setApiStatus('offline');
        setCatalogError(err instanceof Error ? err.message : 'Unable to reach adjudication backend.');
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setCatalogLoading(false);
        }
      });
    return () => controller.abort();
  }, [fetchCatalogData]);

  const updateField = useCallback(<K extends keyof ClaimFormState>(field: K, value: ClaimFormState[K]) => {
    setForm((prev) => ({ ...prev, [field]: value }));
  }, []);

  const selectDemoSample = useCallback(
    (sample: DemoClaimSample) => {
      setSelectedSampleId(sample.sample_id);
      const next = claimToFormState(sample.claim);
      const bill = sample.supporting_bill
        ? new File([sample.supporting_bill], sample.sample_id + '-bill.txt', { type: 'text/plain' })
        : null;
      setForm(next);
      setSubmitError(null);

      setUploadError(null);
      setDocuments((prev) => {
        revokeUrls(prev);
        return bill ? [{ localId: crypto.randomUUID(), file: bill, previewUrl: null,
          extracting: false, extraction: null, extractError: null }] : [];
      });
    },
    [revokeUrls],
  );

  const addFiles = useCallback((fileList: FileList | File[]) => {
    setUploadError(null);
    const next: AttachedDocument[] = [];
    const errors: string[] = [];
    for (const file of Array.from(fileList)) {
      const validation = validateUploadFile(file);
      if (validation) {
        errors.push(validation);
        continue;
      }
      const isImage = file.type.startsWith('image/') || /\.(png|jpe?g)$/i.test(file.name);
      next.push({
        localId: `${file.name}-${file.size}-${crypto.randomUUID()}`,
        file,
        previewUrl: isImage ? URL.createObjectURL(file) : null,
        extracting: false,
        extraction: null,
        extractError: null,
      });
    }
    if (errors.length > 0) {
      setUploadError(errors.join(' '));
    }
    if (next.length > 0) {
      setDocuments((prev) => [...prev, ...next]);
    }
  }, []);

  const removeFile = useCallback((localId: string) => {
    setDocuments((prev) => {
      const target = prev.find((item) => item.localId === localId);
      if (target?.previewUrl) {
        URL.revokeObjectURL(target.previewUrl);
      }
      return prev.filter((item) => item.localId !== localId);
    });
  }, []);

  const previewDocumentExtraction = useCallback(async (localId: string) => {
    const target = docsRef.current.find((item) => item.localId === localId);
    if (!target) return;
    setDocuments((prev) =>
      prev.map((item) =>
        item.localId === localId ? { ...item, extracting: true, extractError: null } : item,
      ),
    );
    try {
      const extraction = await extractDocument(target.file, target.file.name);
      setDocuments((prev) =>
        prev.map((item) =>
          item.localId === localId ? { ...item, extracting: false, extraction } : item,
        ),
      );
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Document extraction failed.';
      setDocuments((prev) =>
        prev.map((item) =>
          item.localId === localId ? { ...item, extracting: false, extractError: message } : item,
        ),
      );
    }
  }, []);

  const submitClaim = useCallback(async () => {
    setSubmitting(true);
    setSubmitError(null);
    try {
      const intake = buildClaimIntake(form);
      const files = documents.map((d) => d.file);
      setSubmittedPolicyId(intake.entities?.policy_id ?? null);
      setSubmittedPolicyVersion(intake.entities?.policy_version ?? null);
      const response = await createClaim(intake, files);
      setApiStatus('online');
      return response;
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Adjudication request failed.');
    } finally {
      setSubmitting(false);
    }
  }, [documents, form]);

  const resetForm = useCallback(() => {
    setSelectedSampleId('');
    setForm(emptyClaimForm());
    setSubmitError(null);
    setUploadError(null);

    setSubmittedPolicyId(null);
    setSubmittedPolicyVersion(null);
    setDocuments((prev) => {
      revokeUrls(prev);
      return [];
    });
  }, [revokeUrls]);

  return {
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
  };
}
