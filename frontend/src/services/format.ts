// Formatting money and checking an uploaded file before it is sent.
export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;
export const ALLOWED_UPLOAD_EXTENSIONS = ['.txt', '.pdf', '.png', '.jpg', '.jpeg'] as const;

/** "INR 7,650.00", or a dash when the amount has not been determined. */
export function formatMoney(amount: string | null | undefined, currency: string | null | undefined): string {
  if (amount === null || amount === undefined || amount.trim() === '') return '—';
  const numeric = Number(amount);
  const code = currency?.trim() ? `${currency.trim()} ` : '';
  if (!Number.isFinite(numeric)) return `${code}${amount}`;
  return code + new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(numeric);
}

export function validateUploadFile(file: { name: string; size: number }): string | null {
  const lower = file.name.toLowerCase();
  if (!ALLOWED_UPLOAD_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
    return `${file.name}: unsupported file type. Use TXT, PDF, PNG, or JPEG.`;
  }
  if (file.size <= 0) return `${file.name}: file is empty.`;
  if (file.size > MAX_UPLOAD_BYTES) return `${file.name}: exceeds the 5 MiB size limit.`;
  return null;
}
