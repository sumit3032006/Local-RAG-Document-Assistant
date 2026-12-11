import {
  Cpu,
  FileText,
  Menu,
  MessageSquarePlus,
  Settings2,
  ShieldCheck,
  WifiOff,
} from 'lucide-react';
import { modelLabel } from '../utils.js';

function HealthPill({ health, healthError, onOpenSetup }) {
  if (healthError) {
    return (
      <button type="button" className="health-pill error" onClick={onOpenSetup}>
        <WifiOff />
        <span>Backend offline</span>
      </button>
    );
  }
  const status = health?.status || 'unknown';
  const label =
    status === 'ok'
      ? 'Engine ready'
      : status === 'degraded'
        ? 'Setup needed'
        : status === 'error'
          ? 'Engine error'
          : 'Checking…';
  return (
    <button
      type="button"
      className={`health-pill ${status}`}
      onClick={onOpenSetup}
      title={
        status === 'ok'
          ? 'Ollama, models, database and vector store are ready'
          : 'Open setup and diagnostics'
      }
    >
      <span className="health-dot" />
      <span>{label}</span>
    </button>
  );
}

export default function ChatHeader({
  title,
  model,
  readyCount,
  scopeAll,
  selectedCount,
  health,
  healthError,
  onOpenSidebar,
  onOpenDocs,
  onOpenSettings,
  onOpenSetup,
  onNewChat,
}) {
  return (
    <header className="chat-header">
      <div className="chat-header-left">
        <button
          type="button"
          className="icon-button mobile-only"
          onClick={onOpenSidebar}
          aria-label="Open conversations"
        >
          <Menu />
        </button>
        <div className="chat-title">
          <div className="chat-title-row">
            <span className="status-orb" aria-hidden="true" />
            <h1 title={title}>{title || 'New conversation'}</h1>
          </div>
          <p>
            <ShieldCheck /> Private · runs on this PC
          </p>
        </div>
      </div>

      <div className="chat-header-actions">
        <span className="model-badge" title="Local generation model">
          <Cpu />
          <span>{modelLabel(model)}</span>
        </span>
        <button type="button" className="scope-pill" onClick={onOpenDocs}>
          <FileText />
          <span>
            {scopeAll
              ? `All documents${readyCount ? ` · ${readyCount}` : ''}`
              : `${selectedCount} selected`}
          </span>
        </button>
        <HealthPill health={health} healthError={healthError} onOpenSetup={onOpenSetup} />
        <button
          type="button"
          className="icon-button header-icon"
          onClick={onNewChat}
          title="New conversation"
          aria-label="New conversation"
        >
          <MessageSquarePlus />
        </button>
        <button
          type="button"
          className="icon-button header-icon"
          onClick={onOpenSettings}
          title="Settings"
          aria-label="Settings"
        >
          <Settings2 />
        </button>
      </div>
    </header>
  );
}
