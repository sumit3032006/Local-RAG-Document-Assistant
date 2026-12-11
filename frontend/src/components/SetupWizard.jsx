import { useCallback, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  CircleDashed,
  Cpu,
  Download,
  ExternalLink,
  HardDrive,
  MemoryStick,
  Play,
  RefreshCw,
  Rocket,
  ShieldCheck,
  SkipForward,
  Sparkles,
  XCircle,
} from 'lucide-react';
import Modal, { ConfirmDialog } from './Modal.jsx';
import { formatApiError, pullModelsStream, startOllama } from '../api.js';
import { modelLabel } from '../utils.js';

function stepIcon(status) {
  if (status === 'ok') return <CheckCircle2 />;
  if (status === 'error') return <XCircle />;
  if (status === 'warning') return <AlertTriangle />;
  return <CircleDashed />;
}

function SystemChips({ system }) {
  if (!system) return null;
  const chips = [];
  if (system.os) {
    chips.push({
      icon: <Cpu />,
      text: system.os.toLowerCase().includes('windows') ? 'Windows' : system.os.split('-')[0],
    });
  }
  if (system.cpu_count) {
    chips.push({ icon: <Cpu />, text: `${system.cpu_count} CPU cores` });
  }
  if (system.memory_gb) {
    chips.push({ icon: <MemoryStick />, text: `${system.memory_gb} GB RAM` });
  }
  if (system.disk_free_gb != null) {
    chips.push({ icon: <HardDrive />, text: `${system.disk_free_gb} GB free` });
  }
  return (
    <div className="system-chips">
      {chips.map((chip, index) => (
        <span key={index}>
          {chip.icon}
          {chip.text}
        </span>
      ))}
    </div>
  );
}

function PullProgress({ pull, onCancel }) {
  if (!pull.active && !pull.error && !pull.message) return null;
  const percent = Math.max(0, Math.min(100, pull.overall || 0));
  return (
    <div className={`pull-panel ${pull.error ? 'has-error' : ''}`} aria-live="polite">
      <div className="pull-heading">
        <span className="pull-spinner">
          {pull.active ? <RefreshCw className="spin" /> : <Download />}
        </span>
        <div>
          <strong>{pull.active ? 'Downloading local AI models' : pull.error ? 'Download interrupted' : 'Model download'}</strong>
          <p>
            {pull.active
              ? `${pull.model || 'Preparing'} · ${pull.status || 'Starting…'}`
              : pull.error || 'The download finished or stopped.'}
          </p>
        </div>
        <span className="pull-percent">{Math.round(percent)}%</span>
      </div>
      <div className="pull-track">
        <span style={{ width: `${percent}%` }} />
      </div>
      <div className="pull-footer">
        <span>
          Large models can take several minutes on a home connection. Keep this window open.
        </span>
        {pull.active && (
          <button type="button" className="link-button" onClick={onCancel}>
            Stop download
          </button>
        )}
      </div>
    </div>
  );
}

export default function SetupWizard({
  open,
  status,
  loading,
  error,
  onRefresh,
  onComplete,
  onSkip,
  onClose,
  notify,
}) {
  const [busy, setBusy] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [runTest, setRunTest] = useState(true);
  const [confirmSkip, setConfirmSkip] = useState(false);
  const [downloadFallback, setDownloadFallback] = useState(false);
  const [pull, setPull] = useState({
    active: false,
    overall: 0,
    model: '',
    status: '',
    error: null,
    message: null,
  });
  const abortRef = useRef(null);

  const completed = Boolean(status?.setup_completed);
  const allReady = Boolean(status?.all_ready);
  const steps = status?.steps || [];
  const doneCount = steps.filter((step) => step.status === 'ok').length;
  const progress = steps.length ? Math.round((doneCount / steps.length) * 100) : 0;
  const missingModels = useMemo(() => {
    if (!status) return [];
    const missing = [];
    if (!status.models?.generation?.installed) missing.push(status.models?.generation?.name);
    if (!status.models?.embedding?.installed) missing.push(status.models?.embedding?.name);
    return missing.filter(Boolean);
  }, [status]);
  const fallbackMissing = Boolean(
    status?.models?.fallback && !status.models.fallback.installed,
  );
  const installed = Boolean(status?.ollama?.installed);
  const running = Boolean(status?.ollama?.running);

  const refresh = useCallback(async () => {
    setActionError(null);
    try {
      await onRefresh?.();
    } catch (err) {
      setActionError(formatApiError(err));
    }
  }, [onRefresh]);

  const start = async () => {
    setBusy('ollama');
    setActionError(null);
    try {
      await startOllama();
      notify?.('Ollama is running.', 'success');
      await onRefresh?.();
    } catch (err) {
      setActionError(formatApiError(err));
    } finally {
      setBusy(null);
    }
  };

  const download = async () => {
    const requested = [...missingModels];
    if (downloadFallback && status?.models?.fallback?.name) {
      requested.push(status.models.fallback.name);
    }
    if (!requested.length) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setActionError(null);
    setPull({
      active: true,
      overall: 0,
      model: '',
      status: 'Connecting to Ollama…',
      error: null,
      message: null,
    });

    try {
      await pullModelsStream(requested, {
        signal: controller.signal,
        onEvent: (event, data) => {
          if (event === 'model_start') {
            setPull((current) => ({
              ...current,
              active: true,
              model: data.model,
              status: 'Starting download…',
              message: data.message,
            }));
          } else if (event === 'progress') {
            setPull((current) => ({
              ...current,
              active: true,
              model: data.model,
              status: data.status,
              overall: data.overall_percent ?? current.overall,
            }));
          } else if (event === 'model_skipped' || event === 'model_done') {
            setPull((current) => ({
              ...current,
              overall: data.overall_percent ?? current.overall,
              status: data.message,
            }));
          } else if (event === 'complete') {
            setPull((current) => ({
              ...current,
              active: false,
              overall: 100,
              status: 'All required models are installed.',
              message: data.message,
            }));
          } else if (event === 'error') {
            setPull((current) => ({
              ...current,
              active: false,
              error: data.message || 'The model download failed.',
            }));
          }
        },
      });
      await onRefresh?.();
      notify?.('Model download finished.', 'success');
    } catch (err) {
      if (err.name === 'AbortError') {
        setPull((current) => ({
          ...current,
          active: false,
          message: 'Download connection closed.',
        }));
      } else {
        const message = formatApiError(err);
        setPull((current) => ({ ...current, active: false, error: message }));
        setActionError(message);
      }
      await onRefresh?.();
    } finally {
      abortRef.current = null;
    }
  };

  const cancelDownload = () => {
    abortRef.current?.abort();
    setPull((current) => ({
      ...current,
      active: false,
      message: 'Download stopped. Ollama may finish the file in the background.',
    }));
    notify?.(
      'Download connection closed. Recheck setup to see whether the model finished.',
      'warning',
    );
  };

  const finish = async () => {
    setBusy('complete');
    setActionError(null);
    try {
      await onComplete?.(runTest);
      notify?.('Setup complete. Your local assistant is ready.', 'success');
    } catch (err) {
      setActionError(formatApiError(err));
    } finally {
      setBusy(null);
    }
  };

  const skip = async () => {
    setBusy('skip');
    setActionError(null);
    try {
      await onSkip?.();
      setConfirmSkip(false);
      notify?.('Setup skipped. You can finish it later from Setup & diagnostics.', 'warning');
    } catch (err) {
      setActionError(formatApiError(err));
    } finally {
      setBusy(null);
    }
  };

  const stepAction = (step) => {
    if (step.id === 'ollama_install' && !installed) {
      return (
        <a
          className="button primary small"
          href={status?.ollama?.download_url || 'https://ollama.com/download/windows'}
          target="_blank"
          rel="noopener noreferrer"
        >
          <Download /> Download Ollama <ExternalLink />
        </a>
      );
    }
    if (step.id === 'ollama_server' && installed && !running) {
      return (
        <button
          type="button"
          className="button primary small"
          onClick={start}
          disabled={busy === 'ollama'}
        >
          {busy === 'ollama' ? <RefreshCw className="spin" /> : <Play />}
          {busy === 'ollama' ? 'Starting…' : 'Start Ollama'}
        </button>
      );
    }
    if (step.id === 'models' && missingModels.length > 0 && running) {
      return (
        <button
          type="button"
          className="button primary small"
          onClick={download}
          disabled={pull.active}
        >
          {pull.active ? <RefreshCw className="spin" /> : <Download />}
          {pull.active ? 'Downloading…' : `Download ${missingModels.length} model${missingModels.length === 1 ? '' : 's'}`}
        </button>
      );
    }
    return null;
  };

  return (
    <>
      <Modal
        open={open}
        onClose={onClose}
        dismissible={completed}
        size="xl"
        className="setup-modal"
        icon={<span className="brand-mark small"><Sparkles /></span>}
        title={completed ? 'Setup & diagnostics' : 'Welcome to your local assistant'}
        subtitle={
          completed
            ? 'Check that every local component is ready to answer questions.'
            : 'A private, offline-first workspace for your documents. Let’s verify the engine.'
        }
      >
        {loading && !status ? (
          <div className="setup-loading">
            <RefreshCw className="spin" />
            <p>Checking your local installation…</p>
          </div>
        ) : error && !status ? (
          <div className="setup-error-state">
            <AlertTriangle />
            <h3>Setup status is unavailable</h3>
            <p>{formatApiError(error)}</p>
            <button type="button" className="button primary" onClick={refresh}>
              <RefreshCw /> Retry
            </button>
          </div>
        ) : status ? (
          <div className="setup-content">
            <div className="setup-hero">
              <div className="setup-hero-copy">
                <span className="setup-eyebrow">
                  <ShieldCheck /> 100% local · no cloud accounts
                </span>
                <h2>
                  {completed
                    ? 'Your engine at a glance'
                    : allReady
                      ? 'Everything is ready to finish'
                      : 'Getting your engine ready'}
                </h2>
                <p>
                  {completed
                    ? 'All processing happens on this computer. Re-run any check below if something stops working.'
                    : 'This one-time setup checks Ollama, downloads the two required models, and verifies that generation works. Nothing is downloaded without your action.'}
                </p>
              </div>
              <div className="setup-progress-card">
                <div className="setup-progress-ring" style={{ '--progress': `${progress}%` }}>
                  <span>{doneCount}/{steps.length}</span>
                </div>
                <div>
                  <strong>{progress}% checks passed</strong>
                  <p>{allReady ? 'Ready for questions' : 'Complete the steps below'}</p>
                </div>
              </div>
            </div>

            <div className="setup-utility-row">
              <SystemChips system={status.system} />
              <div className="setup-utility-actions">
                <button
                  type="button"
                  className="button ghost small"
                  onClick={refresh}
                  disabled={Boolean(busy) || pull.active}
                >
                  <RefreshCw className={busy === 'refresh' ? 'spin' : ''} /> Recheck
                </button>
                {completed && onClose && (
                  <button type="button" className="button ghost small" onClick={onClose}>
                    Close
                  </button>
                )}
              </div>
            </div>

            {allReady && !completed && (
              <div className="setup-ready-banner">
                <CheckCircle2 />
                <div>
                  <strong>All requirements are satisfied</strong>
                  <p>Run the short generation test to finish setup and unlock the assistant.</p>
                </div>
              </div>
            )}

            {actionError && (
              <div className="settings-alert error" role="alert">
                <AlertTriangle />
                <p>{actionError}</p>
              </div>
            )}

            <div className="setup-steps">
              {steps.map((step, index) => {
                const action = stepAction(step);
                return (
                  <div className={`setup-step ${step.status}`} key={step.id}>
                    <div className="setup-step-marker">
                      <span className="setup-step-icon">{stepIcon(step.status)}</span>
                      {index < steps.length - 1 && <span className="setup-step-line" />}
                    </div>
                    <div className="setup-step-body">
                      <div className="setup-step-title">
                        <h3>{step.title}</h3>
                        <span className={`setup-status ${step.status}`}>
                          {step.status === 'ok'
                            ? 'Ready'
                            : step.status === 'error'
                              ? 'Action needed'
                              : step.status === 'warning'
                                ? 'Optional'
                                : 'Pending'}
                        </span>
                      </div>
                      <p>{step.message}</p>
                      {step.id === 'models' && status.models && (
                        <div className="model-check-list">
                          <span className={status.models.generation.installed ? 'installed' : ''}>
                            {status.models.generation.installed ? <Check /> : <CircleDashed />}
                            <strong>{modelLabel(status.models.generation.name)}</strong>
                            <code>{status.models.generation.name}</code>
                          </span>
                          <span className={status.models.embedding.installed ? 'installed' : ''}>
                            {status.models.embedding.installed ? <Check /> : <CircleDashed />}
                            <strong>{modelLabel(status.models.embedding.name)}</strong>
                            <code>{status.models.embedding.name}</code>
                          </span>
                          <span
                            className={
                              status.models.fallback?.installed ? 'installed optional' : 'optional'
                            }
                          >
                            {status.models.fallback?.installed ? <Check /> : <CircleDashed />}
                            <strong>{modelLabel(status.models.fallback?.name)}</strong>
                            <code>optional</code>
                          </span>
                        </div>
                      )}
                      {step.id === 'ollama_install' && !installed && (
                        <p className="setup-help">
                          Install Ollama using the official Windows installer, then return here and
                          press <strong>Recheck</strong>. You do not need to configure it.
                        </p>
                      )}
                      {step.id === 'ollama_install' && installed && (
                        <p className="setup-help">
                          Detected at the default local address. Your documents never leave this PC.
                        </p>
                      )}
                      {step.id === 'models' && missingModels.length > 0 && running && (
                        <label className="setup-option">
                          <input
                            type="checkbox"
                            checked={downloadFallback}
                            onChange={(event) => setDownloadFallback(event.target.checked)}
                            disabled={!fallbackMissing || pull.active}
                          />
                          <span>
                            Also download the smaller fallback model
                            <small>
                              {status.models?.fallback?.name} · optional, useful on low-memory PCs
                            </small>
                          </span>
                        </label>
                      )}
                      {action && <div className="setup-step-action">{action}</div>}
                    </div>
                  </div>
                );
              })}
            </div>

            <PullProgress pull={pull} onCancel={cancelDownload} />

            {!completed && (
              <div className={`setup-finish-card ${allReady ? 'ready' : ''}`}>
                <div className="setup-finish-copy">
                  <span className="settings-section-icon">
                    {allReady ? <Rocket /> : <CircleDashed />}
                  </span>
                  <div>
                    <h3>{allReady ? 'Finish setup' : 'Waiting for the checks above'}</h3>
                    <p>
                      {allReady
                        ? 'This saves your setup state and verifies that Qwen can generate text locally.'
                        : 'Download the models and make sure Ollama is running. Then finish setup.'}
                    </p>
                    {allReady && (
                      <label className="setup-option inline">
                        <input
                          type="checkbox"
                          checked={runTest}
                          onChange={(event) => setRunTest(event.target.checked)}
                          disabled={busy === 'complete'}
                        />
                        <span>
                          Run a short generation test
                          <small>Recommended. Takes a few seconds on CPU.</small>
                        </span>
                      </label>
                    )}
                  </div>
                </div>
                {allReady && (
                  <button
                    type="button"
                    className="button primary"
                    onClick={finish}
                    disabled={Boolean(busy) || pull.active}
                  >
                    {busy === 'complete' ? <RefreshCw className="spin" /> : <ArrowRight />}
                    {busy === 'complete'
                      ? runTest
                        ? 'Verifying local model…'
                        : 'Completing setup…'
                      : 'Finish setup'}
                  </button>
                )}
              </div>
            )}

            {!completed && (
              <div className="setup-footer">
                <p>
                  Setup can be skipped, but question answering needs Ollama and the models. You can
                  return here anytime from Setup & diagnostics.
                </p>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => setConfirmSkip(true)}
                  disabled={Boolean(busy)}
                >
                  <SkipForward /> Skip setup for now
                </button>
              </div>
            )}

            {completed && (
              <div className="setup-footer complete">
                <p>
                  <CheckCircle2 /> Setup is complete. Storage, chat history and documents stay on
                  this computer.
                </p>
                <button type="button" className="button primary" onClick={onClose}>
                  Start asking questions
                </button>
              </div>
            )}
          </div>
        ) : null}
      </Modal>

      <ConfirmDialog
        open={confirmSkip}
        title="Skip setup for now?"
        message="The app will open, but asking questions will not work until Ollama and both models are installed. You can finish setup later from Setup & diagnostics."
        confirmLabel="Skip setup"
        cancelLabel="Keep setting up"
        danger
        busy={busy === 'skip'}
        onCancel={() => setConfirmSkip(false)}
        onConfirm={skip}
      />
    </>
  );
}
