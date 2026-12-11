export function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 KB';
  const units = ['B', 'KB', 'MB', 'GB'];
  const index = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  const value = bytes / 1024 ** index;
  return `${value >= 10 || index === 0 ? Math.round(value) : value.toFixed(1)} ${units[index]}`;
}

export function formatRelativeTime(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  const seconds = Math.round((date.getTime() - Date.now()) / 1000);
  const formatter = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' });
  if (Math.abs(seconds) < 60) return formatter.format(seconds, 'second');
  const minutes = Math.round(seconds / 60);
  if (Math.abs(minutes) < 60) return formatter.format(minutes, 'minute');
  const hours = Math.round(minutes / 60);
  if (Math.abs(hours) < 24) return formatter.format(hours, 'hour');
  const days = Math.round(hours / 24);
  if (Math.abs(days) < 7) return formatter.format(days, 'day');
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

export function formatDate(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

export function extensionOf(name = '') {
  const index = name.lastIndexOf('.');
  return index === -1 ? '' : name.slice(index + 1).toLowerCase();
}

export function fileTypeLabel(type) {
  const map = { pdf: 'PDF', docx: 'DOCX', txt: 'Text', md: 'Markdown' };
  return map[type] || (type || 'File').toUpperCase();
}

export function modelLabel(model = '') {
  if (!model) return 'Local model';
  return model
    .replace(/^qwen2\.5:/i, 'Qwen 2.5 ')
    .replace(/^nomic-embed-text.*/i, 'Nomic Embed')
    .replace(/-/g, ' ');
}

export function titleFromQuestion(question) {
  const compact = question.replace(/\s+/g, ' ').trim();
  if (compact.length <= 60) return compact;
  return `${compact.slice(0, 57).trimEnd()}…`;
}

export const PROCESSING_STATUSES = new Set([
  'uploaded',
  'extracting',
  'chunking',
  'embedding',
  'indexing',
]);

export function isProcessing(document) {
  return Boolean(document && PROCESSING_STATUSES.has(document.status));
}

export function statusLabel(status) {
  const labels = {
    uploaded: 'Queued',
    extracting: 'Extracting text',
    chunking: 'Chunking',
    embedding: 'Embedding',
    indexing: 'Indexing',
    ready: 'Ready',
    failed: 'Failed',
  };
  return labels[status] || status;
}

export function countWords(value = '') {
  return (value.match(/\S+/g) || []).length;
}

export function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}
