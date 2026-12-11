import { useEffect, useRef } from 'react';
import {
  ArrowUp,
  ChevronDown,
  FilePlus2,
  Layers,
  LoaderCircle,
  LockKeyhole,
  Square,
} from 'lucide-react';

export default function Composer({
  value,
  onChange,
  onSend,
  onStop,
  streaming,
  readyCount,
  scopeAll,
  selectedCount,
  onOpenDocs,
  disabled = false,
  engineReady = true,
}) {
  const textareaRef = useRef(null);
  const canSend =
    value.trim().length > 0 && !streaming && !disabled && engineReady && readyCount > 0;
  const maxLength = 4000;

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.style.height = 'auto';
    textarea.style.height = `${Math.min(textarea.scrollHeight, 200)}px`;
  }, [value]);

  const submit = () => {
    if (!canSend) return;
    onSend(value.trim());
  };

  const handleKeyDown = (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <div className="composer-wrap">
      <div className="composer">
        <div className="composer-context">
          <button type="button" className="context-picker" onClick={onOpenDocs}>
            <Layers />
            <span>
              {scopeAll
                ? `All ready documents${readyCount ? ` (${readyCount})` : ''}`
                : `Selected documents (${selectedCount})`}
            </span>
            <ChevronDown />
          </button>
          <button type="button" className="context-add" onClick={onOpenDocs}>
            <FilePlus2 /> Add file
          </button>
        </div>

        <div className="composer-input-row">
          <textarea
            ref={textareaRef}
            className="composer-input"
            value={value}
            onChange={(event) => onChange(event.target.value.slice(0, maxLength))}
            onKeyDown={handleKeyDown}
            rows={1}
            maxLength={maxLength}
            placeholder={
              disabled
                ? 'Loading conversation…'
                : !engineReady
                  ? 'Finish setup to enable local AI answers…'
                  : readyCount === 0
                    ? 'Add a document to start asking questions…'
                    : 'Ask a question about your documents…'
            }
            aria-label="Ask a question about your documents"
            disabled={streaming || disabled}
          />
          {streaming ? (
            <button
              type="button"
              className="send-button stop"
              onClick={onStop}
              title="Stop generating"
              aria-label="Stop generating"
            >
              <Square />
            </button>
          ) : (
            <button
              type="button"
              className="send-button"
              onClick={submit}
              disabled={!canSend}
              title="Send question"
              aria-label="Send question"
            >
              <ArrowUp />
            </button>
          )}
        </div>

        <div className="composer-footer">
          <span className="composer-hint">
            {streaming ? (
              <>
                <LoaderCircle className="spin" /> Generating from your documents…
              </>
            ) : !engineReady ? (
              <>AI engine not ready · open Setup &amp; diagnostics</>
            ) : (
              <>Enter to send · Shift + Enter for a new line</>
            )}
          </span>
          <span className="composer-privacy">
            <LockKeyhole /> Answers stay on this PC
          </span>
          {value.length > 3500 && (
            <span className="composer-count">
              {value.length}/{maxLength}
            </span>
          )}
        </div>
      </div>
      <p className="composer-disclaimer">
        The assistant can make mistakes. Check important answers against the cited source
        passages.
      </p>
    </div>
  );
}
