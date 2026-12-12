// Tests for re-reading a claim while it is being processed.
import assert from 'node:assert/strict';
import test from 'node:test';
import { pollClaim } from '../src/services/pollClaim.ts';
import type { SavedClaim } from '../src/services/api.ts';

test('claim detail keeps polling repeated extraction progress, recovers from a read error and stops on completion', async () => {
  const states = ['processing', 'processing', 'completed'] as const;
  const shown: string[] = [];
  let errors = 0;
  let attempts = 0;
  let stop: (() => void) | undefined;
  try {
    await new Promise<void>((resolve, reject) => {
      const timeout = setTimeout(() => reject(Error('Polling stopped before completion')), 1000);
      stop = pollClaim(async () => {
        attempts++;
        if (attempts === 2) throw Error('Temporary read failure');
        return { adjudication_status: states[shown.length], progress: 17 } as SavedClaim;
      }, record => {
        shown.push(record.adjudication_status);
        if (record.adjudication_status === 'completed') {
          clearTimeout(timeout);
          resolve();
        }
      }, () => { errors++; }, 1);
    });
    await new Promise(resolve => setTimeout(resolve, 12));
    assert.deepEqual(shown, states);
    assert.equal(attempts, 4);
    assert.equal(errors, 1);
  } finally { stop?.(); }
});
