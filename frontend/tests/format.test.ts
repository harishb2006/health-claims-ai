import assert from 'node:assert/strict';
import test from 'node:test';

import {
  MAX_UPLOAD_BYTES,
  buildClaimIntake,
  claimToFormState,
  computeMemberShare,
  emptyClaimForm,
  formatMoney,
  resolvePolicySourceLabel,
  validateUploadFile,
} from '../src/services/format.ts';
import type { PolicySummary } from '../src/types/claims.ts';

test('formatMoney distinguishes undetermined null from verified zero and positive values', () => {
  assert.deepEqual(formatMoney(null, 'INR'), {
    text: 'Undetermined (Null)',
    isUnknown: true,
    isZero: false,
  });
  assert.deepEqual(formatMoney(undefined, 'INR'), {
    text: 'Undetermined (Null)',
    isUnknown: true,
    isZero: false,
  });

  const zero = formatMoney('0.00', 'INR');
  assert.equal(zero.isUnknown, false);
  assert.equal(zero.isZero, true);
  assert.equal(zero.text, 'INR 0.00');

  const positive = formatMoney('8100.00', 'INR');
  assert.equal(positive.isUnknown, false);
  assert.equal(positive.isZero, false);
  assert.equal(positive.text, 'INR 8,100.00');
});

test('buildClaimIntake omits blank fields and preserves confirmed zero vs unknown tri-state', () => {
  const form = emptyClaimForm('C-TEST-1');
  form.active_member = 'true';
  form.elective_cosmetic = 'false';
  form.prior_annual_payments = '';
  form.billed_amount = '10000.00';
  form.symptoms = 'fever, cough';
  form.narrative = '  Emergency visit  ';

  const intake = buildClaimIntake(form);
  assert.equal(intake.claim_id, 'C-TEST-1');
  assert.equal(intake.narrative, 'Emergency visit');
  assert.equal(intake.entities?.active_member, true);
  assert.equal(intake.entities?.elective_cosmetic, false);
  assert.equal(intake.entities?.prior_annual_payments, undefined);
  assert.equal(intake.entities?.billed_amount, '10000.00');
  assert.deepEqual(intake.entities?.symptoms, ['fever', 'cough']);

  const roundTrip = claimToFormState(intake);
  assert.equal(roundTrip.prior_annual_payments, '');
  assert.equal(roundTrip.active_member, 'true');
  assert.equal(roundTrip.elective_cosmetic, 'false');
});

test('validateUploadFile enforces allowed extensions, non-empty, and 5 MiB limit', () => {
  assert.equal(validateUploadFile({ name: 'bill.pdf', size: 1024 }), null);
  assert.equal(validateUploadFile({ name: 'scan.JPEG', size: 2048 }), null);
  assert.match(validateUploadFile({ name: 'macro.exe', size: 100 }) ?? '', /unsupported file type/i);
  assert.match(validateUploadFile({ name: 'empty.txt', size: 0 }) ?? '', /empty/i);
  assert.match(
    validateUploadFile({ name: 'huge.pdf', size: MAX_UPLOAD_BYTES + 1 }) ?? '',
    /5 MiB/i,
  );
});

test('resolvePolicySourceLabel identifies synthetic, public, and unresolved scopes', () => {
  const catalog: PolicySummary[] = [
    {
      policy_id: 'DEMO-CARE',
      policy_version: '2026.1',
      source_type: 'synthetic_policy',
      title: 'Demo Care',
      status: 'Verified rules',
      clauses: [],
      unsupported_notes: [],
    },
    {
      policy_id: 'US-MEDICARE-1395Y',
      policy_version: 'USCODE-2023',
      source_type: 'public_policy',
      title: 'Medicare',
      status: 'Limited public excerpt',
      clauses: [],
      unsupported_notes: [],
    },
  ];

  assert.equal(resolvePolicySourceLabel(catalog, 'DEMO-CARE', '2026.1').kind, 'synthetic');
  assert.equal(resolvePolicySourceLabel(catalog, 'US-MEDICARE-1395Y', 'USCODE-2023').kind, 'public');
  const uploaded: PolicySummary = { ...catalog[0], policy_id: 'TEST', status: 'Searchable only' };
  assert.equal(resolvePolicySourceLabel([uploaded], 'TEST', '2026.1').label, 'Searchable only');
  assert.equal(resolvePolicySourceLabel(catalog, null, null).kind, 'unresolved');
});

test('computeMemberShare calculates exact claimant share and preserves undetermined null', () => {
  assert.equal(computeMemberShare('10000.00', '8100.00', 'INR').text, 'INR 1,900.00');
  assert.equal(computeMemberShare('10000.00', '0.00', 'INR').text, 'INR 10,000.00');
  assert.equal(computeMemberShare('10000.00', '10000.00', 'INR').isZero, true);
  assert.equal(computeMemberShare('10000.00', null, 'INR').isUnknown, true);
  assert.equal(computeMemberShare(null, '8100.00', 'INR').isUnknown, true);
});
