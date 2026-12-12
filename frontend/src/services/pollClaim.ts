// Re-reads a claim every short while until it is completed or failed.
import type { SavedClaim } from './api.ts';

/** Schedule the next read after the previous one settles, even if progress is unchanged. */
export function pollClaim(
  read: (signal: AbortSignal) => Promise<SavedClaim>,
  update: (record: SavedClaim) => void,
  onError: (err: unknown) => void,
  delayMs = 700,
) {
  const controller = new AbortController();
  async function poll() {
    try {
      const latest = await read(controller.signal);
      if (controller.signal.aborted) return;
      update(latest);
      if (latest.adjudication_status === 'completed' || latest.adjudication_status === 'failed') return;
    } catch (err) {
      if (controller.signal.aborted) return;
      onError(err);
    }
    timer = setTimeout(poll, delayMs);
  }
  let timer = setTimeout(poll, delayMs);
  return () => {
    controller.abort();
    clearTimeout(timer);
  };
}
