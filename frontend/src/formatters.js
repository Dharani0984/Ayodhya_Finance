export function formatIndianAmount(value, {currency = true} = {}) {
  if (value === null || value === undefined || value === '') return '—';
  const amount = Number(value);
  if (!Number.isFinite(amount)) return '—';
  const formatted = new Intl.NumberFormat('en-IN', {maximumFractionDigits: 2}).format(amount);
  return currency ? `₹ ${formatted}` : formatted;
}

export function formatDate(value) {
  if (!value) return '—';
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('en-GB', {day: '2-digit', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata'}).format(date);
}

export function maskMobile(value) {
  const digits = String(value || '').replace(/\D/g, '');
  if (digits.length < 5) return value || '—';
  return `${'•'.repeat(Math.min(6, digits.length - 4))}${digits.slice(-4)}`;
}

export function displayName(value) {
  const text = String(value || '').trim();
  if (!text) return '—';
  if (!/^[A-Z0-9_-]+$/.test(text)) return text;
  return text.replace(/[_-]+/g, ' ').toLowerCase().replace(/\b\w/g, letter => letter.toUpperCase());
}
