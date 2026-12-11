import axios from 'axios';

const api = axios.create({
  baseURL: '',
  headers: { Accept: 'application/json' },
  timeout: 60_000,
});

export function formatApiError(error) {
  if (!error) return 'Something went wrong.';
  if (axios.isCancel?.(error) || error.name === 'AbortError') return 'Request cancelled.';
  if (error.code === 'ECONNABORTED') {
    return 'The local backend did not respond in time. It may still be starting up.';
  }
  if (error.code === 'ERR_CANCELED') return 'Request cancelled.';
  if (error.message === 'Network Error') {
    return 'Cannot reach the local backend. Make sure the app server is running.';
  }
  const detail = error?.response?.data?.detail ?? error?.response?.data?.message;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (typeof item === 'string' ? item : item?.msg))
      .filter(Boolean);
    if (messages.length) return messages.join(' ');
  }
  if (detail && typeof detail === 'object' && detail.message) return detail.message;
  if (error?.response?.status) return `Request failed (HTTP ${error.response.status}).`;
  return error.message || 'Something went wrong.';
}

function errorDocument(error) {
  return error?.response?.data?.detail?.document || null;
}

export function isDuplicateError(error) {
  return Boolean(errorDocument(error));
}

export function duplicateDocument(error) {
  return errorDocument(error);
}

// --------------------------------------------------------------------- system
export async function fetchHealth() {
  const { data } = await api.get('/api/health', { timeout: 8_000 });
  return data;
}

export async function fetchSetupStatus() {
  const { data } = await api.get('/api/setup/status', { timeout: 30_000 });
  return data;
}

export async function startOllama() {
  const { data } = await api.post('/api/setup/start-ollama', null, { timeout: 60_000 });
  return data;
}

export async function verifyGeneration() {
  const { data } = await api.post('/api/setup/verify', null, { timeout: 360_000 });
  return data;
}

export async function completeSetup(verify = true) {
  const { data } = await api.post(
    '/api/setup/complete',
    { verify_generation: verify },
    { timeout: 420_000 },
  );
  return data;
}

export async function skipSetup() {
  const { data } = await api.post('/api/setup/skip', null, { timeout: 30_000 });
  return data;
}

// ------------------------------------------------------------------- settings
export async function fetchSettings() {
  const { data } = await api.get('/api/settings');
  return data;
}

export async function saveSettings(values) {
  const { data } = await api.put('/api/settings', values, { timeout: 30_000 });
  return data;
}

// ------------------------------------------------------------------ documents
export async function fetchDocuments() {
  const { data } = await api.get('/api/documents', { timeout: 20_000 });
  return data;
}

export async function uploadDocument(file, { onProgress, signal } = {}) {
  const body = new FormData();
  body.append('file', file);
  const { data } = await api.post('/api/documents/upload', body, {
    timeout: 120_000,
    signal,
    onUploadProgress: (event) => {
      if (!event.total) return;
      onProgress?.(Math.min(99, Math.round((event.loaded / event.total) * 100)));
    },
  });
  onProgress?.(100);
  return data;
}

export async function deleteDocument(documentId) {
  const { data } = await api.delete(`/api/documents/${documentId}`);
  return data;
}

export async function reindexDocument(documentId) {
  const { data } = await api.post(`/api/documents/${documentId}/reindex`);
  return data;
}

export function documentFileUrl(documentId) {
  return `/api/documents/${encodeURIComponent(documentId)}/file`;
}

// ----------------------------------------------------------------------- chat
export async function fetchConversations() {
  const { data } = await api.get('/api/chat/history', { timeout: 20_000 });
  return data;
}

export async function fetchConversation(conversationId) {
  const { data } = await api.get(
    `/api/chat/history/${encodeURIComponent(conversationId)}`,
    { timeout: 20_000 },
  );
  return data;
}

export async function renameConversation(conversationId, title) {
  const { data } = await api.patch(
    `/api/chat/history/${encodeURIComponent(conversationId)}`,
    { title },
  );
  return data;
}

export async function deleteConversation(conversationId) {
  const { data } = await api.delete(
    `/api/chat/history/${encodeURIComponent(conversationId)}`,
  );
  return data;
}

/**
 * Consume a server-sent-event response. The backend emits named events whose
 * data payload is JSON. Returns a promise that resolves when the stream ends.
 */
export async function streamSSE(path, { method = 'POST', body, signal, onEvent } = {}) {
  const response = await fetch(path, {
    method,
    headers: {
      Accept: 'text/event-stream',
      'Content-Type': 'application/json',
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });

  if (!response.ok) {
    let detail = null;
    try {
      const payload = await response.json();
      detail = payload?.detail ?? payload;
    } catch {
      // Non-JSON error body.
    }
    const message =
      typeof detail === 'string'
        ? detail
        : detail?.message || `Request failed (HTTP ${response.status}).`;
    const error = new Error(message);
    error.status = response.status;
    error.detail = detail;
    throw error;
  }

  if (!response.body) {
    throw new Error('The browser could not read the streaming response.');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      let boundary = buffer.indexOf('\n\n');
      while (boundary !== -1) {
        const raw = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        boundary = buffer.indexOf('\n\n');

        let eventName = 'message';
        const dataLines = [];
        for (const line of raw.split(/\r?\n/)) {
          if (line.startsWith('event:')) eventName = line.slice(6).trim();
          else if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart());
        }
        if (!dataLines.length) continue;

        let parsed = dataLines.join('\n');
        try {
          parsed = JSON.parse(parsed);
        } catch {
          // Keep raw string payloads usable.
        }
        onEvent?.(eventName, parsed);
      }
    }
  } finally {
    reader.releaseLock();
  }
}

export async function askQuestionStream(
  { question, conversationId, documentIds },
  { signal, onEvent },
) {
  return streamSSE('/api/chat/ask/stream', {
    signal,
    onEvent,
    body: {
      question,
      conversation_id: conversationId || null,
      document_ids: documentIds,
    },
  });
}

export async function pullModelsStream(models, { signal, onEvent }) {
  return streamSSE('/api/setup/pull-models', {
    signal,
    onEvent,
    body: { models },
  });
}

export default api;
