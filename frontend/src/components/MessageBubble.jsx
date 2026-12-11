import { useState } from 'react';
import {
  AlertTriangle,
  Check,
  Copy,
  ExternalLink,
  FileSearch,
  LoaderCircle,
  Quote,
  Sparkles,
  UserRound,
} from 'lucide-react';
import FileIcon from './Common.jsx';
import RichText from './RichText.jsx';
import { documentFileUrl } from '../api.js';
import { formatRelativeTime, modelLabel, statusLabel } from '../utils.js';

function SourceCard({ messageId, source, expanded, onToggle }) {
  const location =
    source.page_number != null ? `Page ${source.page_number}` : 'No page numbers';
  const match = Math.max(0, Math.round(source.similarity * 100));

  return (
    <article
      className="source-card"
      id={`source-${messageId}-${source.index}`}
      tabIndex={-1}
    >
      <div className="source-card-top">
        <span className="source-number">S{source.index}</span>
        <FileIcon type={source.file_type} size="sm" />
        <div className="source-identity">
          <p title={source.document_name}>{source.document_name}</p>
          <span>
            {location} · {match}% match
          </span>
        </div>
        <a
          className="icon-button source-open"
          href={documentFileUrl(source.document_id)}
          target="_blank"
          rel="noopener noreferrer"
          title={`Open ${source.document_name}`}
          aria-label={`Open ${source.document_name}`}
        >
          <ExternalLink />
        </a>
      </div>
      <p className={`source-excerpt ${expanded ? 'expanded' : ''}`}>{source.excerpt}</p>
      <button type="button" className="source-more" onClick={onToggle}>
        {expanded ? 'Show less' : 'Show passage'}
      </button>
    </article>
  );
}

export default function MessageBubble({ message, onNotify }) {
  const [expandedSources, setExpandedSources] = useState({});
  const [copied, setCopied] = useState(false);
  const isUser = message.role === 'user';
  const isPending = Boolean(message.pending);
  const sources = message.sources || [];

  if (isUser) {
    return (
      <div className="message-row user">
        <div className="message user-message">
          <div className="message-meta user-meta">
            <span>{formatRelativeTime(message.created_at)}</span>
            <span className="avatar avatar-user" aria-hidden="true">
              <UserRound />
            </span>
          </div>
          <div className="user-bubble">{message.content}</div>
        </div>
      </div>
    );
  }

  const copyAnswer = async () => {
    try {
      await navigator.clipboard.writeText(message.content || '');
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1_600);
      onNotify?.('Answer copied to the clipboard.', 'success');
    } catch {
      onNotify?.('The clipboard is unavailable in this browser.', 'error');
    }
  };

  const jumpToSource = (number) => {
    const element = document.getElementById(`source-${message.id}-${number}`);
    if (!element) return;
    element.scrollIntoView({ behavior: 'smooth', block: 'center' });
    element.classList.remove('source-flash');
    // Force a reflow so the animation can replay.
    void element.offsetWidth;
    element.classList.add('source-flash');
    window.setTimeout(() => element.classList.remove('source-flash'), 1_500);
  };

  return (
    <div className="message-row assistant">
      <div className={`message assistant-message ${message.error ? 'has-error' : ''}`}>
        <div className="assistant-heading">
          <span className="avatar avatar-ai" aria-hidden="true">
            <Sparkles />
          </span>
          <div className="assistant-identity">
            <strong>Assistant</strong>
            <span>
              {message.model ? modelLabel(message.model) : 'Local model'}
              {message.latency_ms
                ? ` · ${(message.latency_ms / 1000).toFixed(1)}s`
                : ''}
            </span>
          </div>
          {message.content && !isPending && (
            <button
              type="button"
              className="icon-button copy-button"
              onClick={copyAnswer}
              title="Copy answer"
              aria-label="Copy answer"
            >
              {copied ? <Check /> : <Copy />}
            </button>
          )}
        </div>

        <div className="assistant-body">
          {message.content ? (
            <RichText
              text={message.content}
              sources={sources}
              onCitation={jumpToSource}
            />
          ) : isPending ? (
            <div className="typing-indicator" aria-label="The assistant is preparing an answer">
              <span />
              <span />
              <span />
            </div>
          ) : null}
          {isPending && message.content && <span className="stream-caret" aria-hidden="true" />}

          {message.error && (
            <div className="message-error" role="alert">
              <AlertTriangle />
              <span>{message.error}</span>
            </div>
          )}
          {message.stopped && !message.error && (
            <p className="message-note">Generation stopped. This answer was not saved.</p>
          )}
          {isPending && (
            <p className="message-note">
              <LoaderCircle className="spin" /> Searching your documents and generating an answer…
            </p>
          )}
        </div>

        {sources.length > 0 && !isPending && (
          <section className="sources" aria-label="Sources used for this answer">
            <header className="sources-heading">
              <span className="sources-title">
                <FileSearch />
                {sources.length} {sources.length === 1 ? 'source' : 'sources'}
              </span>
              <span className="sources-hint">
                <Quote /> Verified from your documents
              </span>
            </header>
            <div className="source-grid">
              {sources.map((source) => (
                <SourceCard
                  key={`${source.chunk_id}-${source.index}`}
                  messageId={message.id}
                  source={source}
                  expanded={Boolean(expandedSources[source.index])}
                  onToggle={() =>
                    setExpandedSources((current) => ({
                      ...current,
                      [source.index]: !current[source.index],
                    }))
                  }
                />
              ))}
            </div>
          </section>
        )}

        {!isPending && message.status === 'failed' && !message.error && (
          <p className="message-note">{statusLabel(message.status)}</p>
        )}
      </div>
    </div>
  );
}
