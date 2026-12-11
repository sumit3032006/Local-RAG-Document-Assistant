import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FolderOpen,
  LoaderCircle,
  RefreshCw,
  RotateCcw,
  Trash2,
  UploadCloud,
  X,
} from 'lucide-react';
import FileIcon from './Common.jsx';
import {
  duplicateDocument,
  formatApiError,
  isDuplicateError,
  uploadDocument,
} from '../api.js';
import {
  extensionOf,
  fileTypeLabel,
  formatBytes,
  formatRelativeTime,
  isProcessing,
  statusLabel,
} from '../utils.js';

const SUPPORTED = ['pdf', 'docx', 'txt', 'md'];
const FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'ready', label: 'Ready' },
  { id: 'processing', label: 'Indexing' },
  { id: 'issues', label: 'Issues' },
];

function newQueueId() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  return `upload-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function statusTone(document) {
  if (document.status === 'ready') return 'ready';
  if (document.status === 'failed') return 'failed';
  return 'processing';
}

function ScopeSwitch({ scopeAll, onChange, selectedCount, readyCount }) {
  return (
    <div className="scope-switch">
      <div>
        <strong>{scopeAll ? 'Searching all ready documents' : 'Searching selected documents'}</strong>
        <p>
          {scopeAll
            ? 'Questions can draw on every indexed file.'
            : `${selectedCount} of ${readyCount} ready documents selected.`}
        </p>
      </div>
      <label className="switch" title="Use every ready document">
        <input
          type="checkbox"
          checked={scopeAll}
          onChange={(event) => onChange(event.target.checked)}
        />
        <span className="switch-track">
          <span className="switch-thumb" />
        </span>
        <span className="switch-label">All</span>
      </label>
    </div>
  );
}

function UploadQueue({ queue, onDismiss, onRetry, onOpenDocument }) {
  if (!queue.length) return null;
  return (
    <div className="upload-queue" aria-live="polite">
      {queue.map((item) => (
        <div key={item.id} className={`upload-item ${item.status}`}>
          <span className="upload-item-icon">
            {item.status === 'uploading' ? (
              <LoaderCircle className="spin" />
            ) : item.status === 'success' ? (
              <CheckCircle2 />
            ) : item.status === 'duplicate' ? (
              <AlertTriangle />
            ) : item.status === 'error' ? (
              <AlertCircle />
            ) : (
              <UploadCloud />
            )}
          </span>
          <div className="upload-item-main">
            <div className="upload-item-heading">
              <strong title={item.name}>{item.name}</strong>
              <span>{formatBytes(item.size)}</span>
            </div>
            {item.status === 'uploading' && (
              <div className="mini-progress">
                <span style={{ width: `${item.progress}%` }} />
              </div>
            )}
            {item.status === 'success' && <p>Uploaded. Indexing has started.</p>}
            {item.status === 'duplicate' && (
              <p>
                Already in your library.{' '}
                {item.existingId && (
                  <button
                    type="button"
                    className="link-button"
                    onClick={() => onOpenDocument(item.existingId)}
                  >
                    Show existing file
                  </button>
                )}
              </p>
            )}
            {item.status === 'error' && <p>{item.error}</p>}
            {item.status === 'uploading' && <p>{item.progress}% uploaded</p>}
          </div>
          <div className="upload-item-actions">
            {item.status === 'error' && (
              <button
                type="button"
                className="icon-button tiny"
                onClick={() => onRetry(item.id)}
                title="Retry upload"
              >
                <RotateCcw />
              </button>
            )}
            {item.status !== 'uploading' && (
              <button
                type="button"
                className="icon-button tiny"
                onClick={() => onDismiss(item.id)}
                title="Dismiss"
                aria-label="Dismiss upload"
              >
                <X />
              </button>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

function DocumentRow({
  document,
  scopeAll,
  selected,
  highlighted,
  onToggleSelected,
  onDelete,
  onReindex,
  onNotify,
}) {
  const tone = statusTone(document);
  const processing = isProcessing(document);
  const disabledSelection = document.status !== 'ready' || scopeAll;
  const warning = document.warnings?.[0];

  return (
    <article
      className={`document-row ${tone} ${highlighted ? 'highlighted' : ''}`}
      id={`document-${document.id}`}
    >
      <div className="document-row-top">
        <label
          className={`doc-check ${disabledSelection ? 'disabled' : ''}`}
          title={
            document.status !== 'ready'
              ? 'Available after indexing finishes'
              : scopeAll
                ? 'Turn off “All” to select individual documents'
                : selected
                  ? 'Exclude from questions'
                  : 'Include in questions'
          }
        >
          <input
            type="checkbox"
            checked={scopeAll || selected}
            disabled={disabledSelection}
            onChange={() => onToggleSelected(document.id)}
            aria-label={`Use ${document.filename} for questions`}
          />
          <span />
        </label>

        <FileIcon type={document.file_type} />

        <div className="document-identity">
          <div className="document-name-line">
            <strong title={document.filename}>{document.filename}</strong>
            <span className={`status-chip ${tone}`}>
              <span className="status-dot" /> {statusLabel(document.status)}
            </span>
          </div>
          <p className="document-meta">
            <span>{fileTypeLabel(document.file_type)}</span>
            <span>{formatBytes(document.size_bytes)}</span>
            {document.page_count ? <span>{document.page_count} pages</span> : null}
            {document.chunk_count ? <span>{document.chunk_count} chunks</span> : null}
            <span>{formatRelativeTime(document.uploaded_at)}</span>
          </p>
        </div>

        <div className="document-actions">
          {document.status === 'ready' && (
            <a
              className="icon-button tiny"
              href={`/api/documents/${encodeURIComponent(document.id)}/file`}
              target="_blank"
              rel="noopener noreferrer"
              title="Open original file"
              aria-label={`Open ${document.filename}`}
            >
              <ExternalLink />
            </a>
          )}
          {!processing && (
            <button
              type="button"
              className="icon-button tiny"
              onClick={() => onReindex(document)}
              title={document.status === 'failed' ? 'Retry indexing' : 'Re-index document'}
              aria-label={`Re-index ${document.filename}`}
            >
              <RefreshCw />
            </button>
          )}
          {!processing && (
            <button
              type="button"
              className="icon-button tiny danger-hover"
              onClick={() => onDelete(document)}
              title="Delete document"
              aria-label={`Delete ${document.filename}`}
            >
              <Trash2 />
            </button>
          )}
          {processing && <LoaderCircle className="spin muted-icon" aria-label="Processing" />}
        </div>
      </div>

      {processing && (
        <div className="document-progress">
          <div className="progress-track">
            <span style={{ width: `${Math.max(4, document.progress || 0)}%` }} />
          </div>
          <span>{document.progress || 0}%</span>
        </div>
      )}

      {document.error && (
        <div className="document-alert error" role="alert">
          <AlertCircle />
          <span>{document.error}</span>
        </div>
      )}
      {!document.error && warning && (
        <div className="document-alert note">
          <AlertTriangle />
          <span>{warning}</span>
        </div>
      )}
    </article>
  );
}

export default function DocumentPanel({
  open,
  onClose,
  documents,
  loading,
  loadError,
  onRefresh,
  scopeAll,
  onScopeAllChange,
  selectedIds,
  onToggleSelected,
  onSelectAll,
  onNotify,
  maxUploadMb,
  onDocumentDeleted,
  onDocumentReindexed,
}) {
  const [filter, setFilter] = useState('all');
  const [queue, setQueue] = useState([]);
  const [dragActive, setDragActive] = useState(false);
  const [highlightId, setHighlightId] = useState(null);
  const inputRef = useRef(null);
  const dragCounter = useRef(0);
  const queueRef = useRef(queue);
  queueRef.current = queue;

  const readyDocs = documents.filter((document) => document.status === 'ready');
  const processingDocs = documents.filter(isProcessing);
  const issueDocs = documents.filter((document) => document.status === 'failed');
  const filtered = useMemo(() => {
    if (filter === 'ready') return readyDocs;
    if (filter === 'processing') return processingDocs;
    if (filter === 'issues') return issueDocs;
    return documents;
  }, [documents, filter, readyDocs, processingDocs, issueDocs]);

  useEffect(() => {
    if (!highlightId) return undefined;
    const timer = window.setTimeout(() => setHighlightId(null), 3_200);
    return () => window.clearTimeout(timer);
  }, [highlightId]);

  const updateQueueItem = useCallback((id, patch) => {
    setQueue((current) =>
      current.map((item) => (item.id === id ? { ...item, ...patch } : item)),
    );
  }, []);

  const uploadOne = useCallback(
    async (item) => {
      updateQueueItem(item.id, { status: 'uploading', progress: 0, error: null });
      try {
        await uploadDocument(item.file, {
          onProgress: (progress) => updateQueueItem(item.id, { progress }),
        });
        updateQueueItem(item.id, { status: 'success', progress: 100 });
        onNotify?.(`“${item.name}” uploaded. Indexing has started.`, 'success');
        await onRefresh?.({ silent: true });
      } catch (error) {
        if (isDuplicateError(error)) {
          const existing = duplicateDocument(error);
          updateQueueItem(item.id, {
            status: 'duplicate',
            error: formatApiError(error),
            existingId: existing?.id || null,
          });
          onNotify?.(`“${item.name}” is already in your library.`, 'warning');
          if (existing?.id) {
            setHighlightId(existing.id);
            window.setTimeout(() => {
              document
                .getElementById(`document-${existing.id}`)
                ?.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }, 80);
          }
        } else {
          updateQueueItem(item.id, { status: 'error', error: formatApiError(error) });
          onNotify?.(formatApiError(error), 'error');
        }
      }
    },
    [onNotify, onRefresh, updateQueueItem],
  );

  const addFiles = useCallback(
    (fileList) => {
      const files = Array.from(fileList || []);
      if (!files.length) return;
      const maxBytes = (maxUploadMb || 25) * 1024 * 1024;
      const accepted = [];
      const rejected = [];

      for (const file of files) {
        const extension = extensionOf(file.name);
        if (!SUPPORTED.includes(extension)) {
          rejected.push({
            id: newQueueId(),
            name: file.name,
            size: file.size,
            progress: 0,
            status: 'error',
            file,
            error: 'Unsupported file type. Use PDF, DOCX, TXT or Markdown.',
          });
          continue;
        }
        if (file.size === 0) {
          rejected.push({
            id: newQueueId(),
            name: file.name,
            size: file.size,
            progress: 0,
            status: 'error',
            file,
            error: 'This file is empty.',
          });
          continue;
        }
        if (file.size > maxBytes) {
          rejected.push({
            id: newQueueId(),
            name: file.name,
            size: file.size,
            progress: 0,
            status: 'error',
            file,
            error: `File exceeds the ${maxUploadMb || 25} MB limit.`,
          });
          continue;
        }
        accepted.push({
          id: newQueueId(),
          name: file.name,
          size: file.size,
          progress: 0,
          status: 'queued',
          file,
          error: null,
        });
      }

      if (rejected.length) {
        setQueue((current) => [...rejected, ...current]);
        onNotify?.(`${rejected.length} file${rejected.length === 1 ? '' : 's'} could not be added.`, 'warning');
      }
      if (accepted.length) {
        setQueue((current) => [...accepted, ...current]);
        // Sequential uploads keep CPU use predictable and preserve queue order.
        (async () => {
          for (const item of accepted) {
            await uploadOne(item);
          }
        })();
      }
    },
    [maxUploadMb, onNotify, uploadOne],
  );

  const retry = useCallback(
    (id) => {
      const item = queueRef.current.find((entry) => entry.id === id);
      if (item?.file) uploadOne(item);
    },
    [uploadOne],
  );

  const openPicker = () => inputRef.current?.click();

  const handleDragEnter = (event) => {
    event.preventDefault();
    if (!event.dataTransfer?.types?.includes('Files')) return;
    dragCounter.current += 1;
    setDragActive(true);
  };
  const handleDragLeave = (event) => {
    event.preventDefault();
    dragCounter.current = Math.max(0, dragCounter.current - 1);
    if (dragCounter.current === 0) setDragActive(false);
  };
  const handleDrop = (event) => {
    event.preventDefault();
    dragCounter.current = 0;
    setDragActive(false);
    addFiles(event.dataTransfer?.files);
  };

  const showExisting = (id) => {
    setFilter('all');
    setHighlightId(id);
    window.setTimeout(() => {
      document.getElementById(`document-${id}`)?.scrollIntoView({
        behavior: 'smooth',
        block: 'center',
      });
    }, 80);
  };

  return (
    <>
      <div
        className={`doc-panel-backdrop ${open ? 'visible' : ''}`}
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        className={`document-panel ${open ? 'open' : ''}`}
        aria-label="Document library"
        aria-hidden={!open}
      >
        <header className="panel-header">
          <div>
            <p className="eyebrow">Your sources</p>
            <h2>Document library</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close library">
            <X />
          </button>
        </header>

        <div className="panel-scroll">
          <div
            className={`dropzone ${dragActive ? 'dragging' : ''}`}
            onDragEnter={handleDragEnter}
            onDragOver={(event) => event.preventDefault()}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            onClick={openPicker}
            onKeyDown={(event) => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                openPicker();
              }
            }}
            role="button"
            tabIndex={0}
            aria-label="Upload documents"
          >
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,.docx,.txt,.md"
              multiple
              className="visually-hidden"
              onChange={(event) => {
                addFiles(event.target.files);
                event.target.value = '';
              }}
            />
            <span className="dropzone-icon">
              <UploadCloud />
            </span>
            <strong>{dragActive ? 'Drop your files here' : 'Drop files here or click to browse'}</strong>
            <span>
              PDF, DOCX, TXT, MD · up to {maxUploadMb || 25} MB each · multiple files welcome
            </span>
          </div>

          <UploadQueue
            queue={queue}
            onDismiss={(id) => setQueue((current) => current.filter((item) => item.id !== id))}
            onRetry={retry}
            onOpenDocument={showExisting}
          />

          <ScopeSwitch
            scopeAll={scopeAll}
            onChange={onScopeAllChange}
            selectedCount={scopeAll ? readyDocs.length : selectedIds.length}
            readyCount={readyDocs.length}
          />

          {!scopeAll && (
            <div className="select-row">
              <span>
                {selectedIds.length} of {readyDocs.length} ready documents selected
              </span>
              <button
                type="button"
                className="link-button"
                onClick={onSelectAll}
                disabled={selectedIds.length === readyDocs.length}
              >
                Select all
              </button>
            </div>
          )}

          <div className="library-toolbar">
            <div className="filter-tabs" role="tablist" aria-label="Filter documents">
              {FILTERS.map((entry) => {
                const count =
                  entry.id === 'all'
                    ? documents.length
                    : entry.id === 'ready'
                      ? readyDocs.length
                      : entry.id === 'processing'
                        ? processingDocs.length
                        : issueDocs.length;
                return (
                  <button
                    key={entry.id}
                    type="button"
                    role="tab"
                    aria-selected={filter === entry.id}
                    className={`filter-tab ${filter === entry.id ? 'active' : ''}`}
                    onClick={() => setFilter(entry.id)}
                  >
                    {entry.label}
                    {count > 0 && <span>{count}</span>}
                  </button>
                );
              })}
            </div>
            <button
              type="button"
              className="icon-button tiny"
              onClick={() => onRefresh?.()}
              title="Refresh library"
              aria-label="Refresh library"
            >
              <RefreshCw className={loading ? 'spin' : ''} />
            </button>
          </div>

          {loadError && (
            <div className="panel-error" role="alert">
              <AlertCircle />
              <span>{formatApiError(loadError)}</span>
              <button type="button" className="link-button" onClick={() => onRefresh?.()}>
                Retry
              </button>
            </div>
          )}

          <div className="document-list">
            {filtered.length === 0 && !loadError ? (
              <div className="library-empty">
                <FolderOpen />
                <p>
                  {documents.length === 0
                    ? 'No documents yet. Add your first file above.'
                    : filter === 'issues'
                      ? 'No failed documents. Everything looks healthy.'
                      : 'No documents in this view.'}
                </p>
              </div>
            ) : (
              filtered.map((document) => (
                <DocumentRow
                  key={document.id}
                  document={document}
                  scopeAll={scopeAll}
                  selected={selectedIds.includes(document.id)}
                  highlighted={highlightId === document.id}
                  onToggleSelected={onToggleSelected}
                  onNotify={onNotify}
                  onDelete={onDocumentDeleted}
                  onReindex={onDocumentReindexed}
                />
              ))
            )}
          </div>

          <div className="library-note">
            <p>
              <strong>Privacy:</strong> files are stored and indexed on this computer. Nothing is
              sent to a cloud service.
            </p>
            <p>
              Changing chunk size or the embedding model in Settings requires re-indexing existing
              documents.
            </p>
          </div>
        </div>
      </aside>
    </>
  );
}
