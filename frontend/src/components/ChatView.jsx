import { useEffect, useRef } from 'react';
import {
  ArrowRight,
  BookOpenCheck,
  FilePlus2,
  LoaderCircle,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import MessageBubble from './MessageBubble.jsx';
import { isProcessing } from '../utils.js';

const STARTERS = [
  {
    title: 'Summarize the key points',
    question: 'Summarize the key points covered in my documents.',
  },
  {
    title: 'Find important details',
    question: 'What are the most important facts and details in these documents?',
  },
  {
    title: 'Explain a concept',
    question: 'Explain the main concepts in these documents in simple terms.',
  },
  {
    title: 'Compare the topics',
    question: 'What are the main topics, and how do they relate to each other?',
  },
];

function EmptyState({ readyDocs, allDocuments, scopeAll, selectedIds, onSuggestion, onOpenDocuments }) {
  const scopedDocs = scopeAll
    ? readyDocs
    : readyDocs.filter((document) => selectedIds.includes(document.id));
  const processing = allDocuments.filter(isProcessing).length;

  return (
    <div className="empty-state">
      <div className="empty-hero">
        <span className="empty-logo">
          <Sparkles />
        </span>
        <p className="eyebrow">Private, grounded answers</p>
        <h1>Ask your documents anything</h1>
        <p className="empty-copy">
          Upload PDFs, Word files, text and Markdown. Every answer is generated on this
          computer and cites the exact passages it used.
        </p>
      </div>

      {readyDocs.length === 0 ? (
        <div className="empty-callout">
          <span className="empty-callout-icon">
            <FilePlus2 />
          </span>
          <div>
            <h2>{processing ? 'Your documents are being indexed' : 'Add your first document'}</h2>
            <p>
              {processing
                ? 'This usually takes a few seconds to a couple of minutes on CPU. You can keep this window open.'
                : 'Drop in a PDF, DOCX, TXT or MD file to get started. Everything stays on your computer.'}
            </p>
          </div>
          {!processing && (
            <button type="button" className="button primary" onClick={onOpenDocuments}>
              <FilePlus2 /> Add documents
            </button>
          )}
          {processing > 0 && (
            <span className="processing-pill">
              <LoaderCircle className="spin" /> {processing} indexing
            </span>
          )}
        </div>
      ) : (
        <>
          <div className="context-card">
            <div className="context-card-heading">
              <BookOpenCheck />
              <div>
                <strong>
                  {scopedDocs.length === 0
                    ? 'All ready documents'
                    : scopeAll
                      ? `Searching all ${readyDocs.length} ready documents`
                      : `Searching ${scopedDocs.length} selected ${
                          scopedDocs.length === 1 ? 'document' : 'documents'
                        }`}
                </strong>
                <span>{scopedDocs.slice(0, 4).map((document) => document.filename).join(' · ')}</span>
              </div>
              <button type="button" className="button ghost small" onClick={onOpenDocuments}>
                Manage
              </button>
            </div>
          </div>

          <div className="starter-grid">
            {STARTERS.map((starter) => (
              <button
                type="button"
                className="starter-card"
                key={starter.title}
                onClick={() => onSuggestion(starter.question)}
              >
                <span>{starter.title}</span>
                <ArrowRight />
              </button>
            ))}
          </div>
        </>
      )}

      <p className="privacy-note">
        <ShieldCheck /> Local only. No account, no cloud AI, no document uploads to the internet.
      </p>
    </div>
  );
}

export default function ChatView({
  messages,
  streaming,
  loadingHistory,
  readyDocs,
  allDocuments,
  scopeAll,
  selectedIds,
  onSuggestion,
  onOpenDocuments,
  onNotify,
}) {
  const listRef = useRef(null);
  const stickToBottom = useRef(true);

  useEffect(() => {
    const element = listRef.current;
    if (!element || !stickToBottom.current) return;
    element.scrollTo({
      top: element.scrollHeight,
      behavior: streaming ? 'auto' : 'smooth',
    });
  }, [messages, streaming]);

  const handleScroll = () => {
    const element = listRef.current;
    if (!element) return;
    const distance =
      element.scrollHeight - element.scrollTop - element.clientHeight;
    stickToBottom.current = distance < 160;
  };

  if (loadingHistory) {
    return (
      <div className="chat-scroll loading-history">
        <div className="skeleton-stack">
          <span className="skeleton skeleton-user" />
          <span className="skeleton skeleton-assistant" />
          <span className="skeleton skeleton-user short" />
          <span className="skeleton skeleton-assistant tall" />
        </div>
      </div>
    );
  }

  if (!messages.length) {
    return (
      <div className="chat-scroll empty-scroll" ref={listRef}>
        <EmptyState
          readyDocs={readyDocs}
          allDocuments={allDocuments}
          scopeAll={scopeAll}
          selectedIds={selectedIds}
          onSuggestion={onSuggestion}
          onOpenDocuments={onOpenDocuments}
        />
      </div>
    );
  }

  return (
    <div className="chat-scroll" ref={listRef} onScroll={handleScroll}>
      <div className="message-list">
        {messages.map((message) => (
          <MessageBubble key={message.id} message={message} onNotify={onNotify} />
        ))}
        <div className="scroll-sentinel" aria-hidden="true" />
      </div>
    </div>
  );
}
