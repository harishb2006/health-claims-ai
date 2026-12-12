// Tests for money formatting and upload file checks.
import assert from 'node:assert/strict';
import test from 'node:test';

import { buildClaim, emptyForm, formProblem } from '../src/services/claimForm.ts';
import { MAX_UPLOAD_BYTES, formatMoney, validateUploadFile } from '../src/services/format.ts';

test('formatMoney shows a dash for an undetermined amount and keeps a real zero', () => {
  assert.equal(formatMoney(null, 'INR'), '—');
  assert.equal(formatMoney('0.00', 'INR'), 'INR 0.00');
  assert.equal(formatMoney('100000', 'INR'), 'INR 1,00,000.00');
});

test('upload validation rejects wrong types, empty and oversized files', () => {
  assert.equal(validateUploadFile({ name: 'bill.pdf', size: 10 }), null);
  assert.match(validateUploadFile({ name: 'bill.docx', size: 10 }) ?? '', /unsupported/);
  assert.match(validateUploadFile({ name: 'bill.pdf', size: 0 }) ?? '', /empty/);
  assert.match(validateUploadFile({ name: 'bill.pdf', size: MAX_UPLOAD_BYTES + 1 }) ?? '', /limit/);
});

test('buildClaim leaves blank fields out and types each document', () => {
  const form = { ...emptyForm(), patient_name: 'Asha Rao', policy: 'DEMO-CARE|2026.1', elective_cosmetic: 'no' };
  const { claim, uploads } = buildClaim(form, { final_bill: new File(['x'], 'bill.txt', { type: 'text/plain' }) });

  assert.equal(claim.require_documents, true);
  assert.deepEqual(claim.entities, {
    patient_name: 'Asha Rao',
    currency: 'INR',
    policy_id: 'DEMO-CARE',
    policy_version: '2026.1',
    elective_cosmetic: false,
  });
  assert.deepEqual(claim.documents, [
    { document_id: 'final_bill', document_type: 'final_bill', file_name: 'final_bill-bill.txt' },
  ]);
  assert.equal(uploads[0].name, 'final_bill-bill.txt');
});

test('amounts typed with symbols are cleaned and bad values are explained', () => {
  const form = { ...emptyForm(), billed_amount: '₹ 45,000', prior_annual_payments: 'Rs. 0', currency: 'rs' };
  assert.equal(formProblem(form), '');
  assert.equal(buildClaim(form, {}).claim.entities?.billed_amount, '45000');
  assert.equal(buildClaim(form, {}).claim.entities?.prior_annual_payments, '0');
  assert.equal(buildClaim(form, {}).claim.entities?.currency, 'INR');
  assert.match(formProblem({ ...form, billed_amount: 'forty' }), /Claimed amount/);
  assert.match(formProblem({ ...form, service_start: '2026-05-02', service_end: '2026-05-01' }), /before/);
});
