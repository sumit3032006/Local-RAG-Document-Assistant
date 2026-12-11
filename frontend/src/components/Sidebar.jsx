import { useMemo, useRef, useState } from 'react';
import {
  Activity,
  BookOpenText,
  Files,
  MessageSquare,
  Pencil,
  Plus,
  Search,
  Settings2,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import { formatRelativeTime } from '../utils.js';

function ConversationItem({
  conversation,
  active,
  onSelect,
  onRename,
  onDelete,
  onAfterAction,
}) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(conversation.title);
  const [saving, setSaving] = useState(false);
  const inputRef = useRef(null);

  const startEditing = (event) => {
    event.stopPropagation();
    setValue(conversation.title);
    setEditing(true);
    window.setTimeout(() => inputRef.current?.select(), 20);
  };

  const commit = async () => {
    const title = value.replace(/\s+/g, ' ').trim();
    if (!title || title === conversation.title) {
      setEditing(false);
      return;
    }
    setSaving(true);
    try {
      await onRename(conversation.id, title);
      setEditing(false);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className={`conversation-item ${active ? 'active' : ''}`}>
      {editing ? (
        <div className="conversation-edit">
          <input
            ref={inputRef}
            value={value}
            onChange={(event) => setValue(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault();
                commit();
              } else if (event.key === 'Escape') {
                setEditing(false);
              }
            }}
            onBlur={commit}
            maxLength={120}
            disabled={saving}
            aria-label="Conversation title"
          />
        </div>
      ) : (
        <button
          type="button"
          className="conversation-main"
          onClick={() => {
            onSelect(conversation.id);
            onAfterAction?.();
          }}
        >
          <span className="conversation-icon">
            <MessageSquare />
          </span>
          <span className="conversation-copy">
            <span className="conversation-title">{conversation.title}</span>
            <span className="conversation-sub">
              {conversation.last_message
                ? conversation.last_message
                : `${conversation.message_count || 0} messages`}
            </span>
          </span>
          <span className="conversation-time">
            {formatRelativeTime(conversation.updated_at)}
          </span>
        </button>
      )}
      {!editing && (
        <div className="conversation-actions">
          <button
            type="button"
            className="icon-button tiny"
            onClick={startEditing}
            title="Rename conversation"
            aria-label={`Rename ${conversation.title}`}
          >
            <Pencil />
          </button>
          <button
            type="button"
            className="icon-button tiny danger-hover"
            onClick={(event) => {
              event.stopPropagation();
              onDelete(conversation);
            }}
            title="Delete conversation"
            aria-label={`Delete ${conversation.title}`}
          >
            <Trash2 />
          </button>
        </div>
      )}
    </div>
  );
}

export default function Sidebar({
  conversations,
  activeId,
  onSelect,
  onNew,
  onRename,
  onDelete,
  onOpenDocs,
  onOpenSettings,
  onOpenSetup,
  readyCount,
  processingCount,
  health,
  open,
  onClose,
  version,
}) {
  const [query, setQuery] = useState('');
  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) return conversations;
    return conversations.filter(
      (conversation) =>
        conversation.title.toLowerCase().includes(term) ||
        (conversation.last_message || '').toLowerCase().includes(term),
    );
  }, [conversations, query]);

  const healthStatus = health?.status || 'unknown';

  return (
    <>
      <div
        className={`sidebar-backdrop ${open ? 'visible' : ''}`}
        onClick={onClose}
        aria-hidden="true"
      />
      <aside className={`sidebar ${open ? 'open' : ''}`} aria-label="Conversations">
        <header className="sidebar-brand">
          <span className="brand-mark" aria-hidden="true">
            <BookOpenText />
          </span>
          <div className="brand-copy">
            <strong>Local RAG</strong>
            <span>Document Assistant</span>
          </div>
          <button
            type="button"
            className="icon-button mobile-only sidebar-close"
            onClick={onClose}
            aria-label="Close conversations"
          >
            <X />
          </button>
        </header>

        <button type="button" className="new-chat-button" onClick={onNew}>
          <Plus />
          <span>New conversation</span>
        </button>

        <div className="sidebar-search">
          <Search />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search conversations"
            aria-label="Search conversations"
          />
          {query && (
            <button
              type="button"
              className="icon-button tiny"
              onClick={() => setQuery('')}
              aria-label="Clear search"
            >
              <X />
            </button>
          )}
        </div>

        <div className="sidebar-section-label">
          <span>History</span>
          <span>{conversations.length}</span>
        </div>

        <div className="conversation-list">
          {filtered.length === 0 ? (
            <div className="conversation-empty">
              <MessageSquare />
              <p>{query ? 'No conversations match your search.' : 'Your chats will appear here.'}</p>
            </div>
          ) : (
            filtered.map((conversation) => (
              <ConversationItem
                key={conversation.id}
                conversation={conversation}
                active={conversation.id === activeId}
                onSelect={onSelect}
                onRename={onRename}
                onDelete={onDelete}
                onAfterAction={onClose}
              />
            ))
          )}
        </div>

        <footer className="sidebar-footer">
          <button type="button" className="sidebar-action" onClick={onOpenDocs}>
            <span className="sidebar-action-icon docs">
              <Files />
            </span>
            <span className="sidebar-action-copy">
              <strong>Document library</strong>
              <span>
                {readyCount} ready
                {processingCount > 0 ? ` · ${processingCount} indexing` : ''}
              </span>
            </span>
            <span className="sidebar-count">{readyCount}</span>
          </button>

          <button type="button" className="sidebar-action" onClick={onOpenSettings}>
            <span className="sidebar-action-icon">
              <Settings2 />
            </span>
            <span className="sidebar-action-copy">
              <strong>Settings</strong>
              <span>Models, retrieval, theme</span>
            </span>
          </button>

          <button
            type="button"
            className={`sidebar-action ${healthStatus !== 'ok' ? 'attention' : ''}`}
            onClick={onOpenSetup}
          >
            <span className="sidebar-action-icon">
              <Activity />
            </span>
            <span className="sidebar-action-copy">
              <strong>Setup & diagnostics</strong>
              <span>
                {healthStatus === 'ok'
                  ? 'All systems ready'
                  : healthStatus === 'degraded'
                    ? 'Attention needed'
                    : 'Check local engine'}
              </span>
            </span>
            <span className={`health-dot ${healthStatus}`} />
          </button>

          <div className="sidebar-privacy">
            <ShieldCheck />
            <span>100% local · v{version || '1.0.0'}</span>
          </div>
        </footer>
      </aside>
    </>
  );
}
