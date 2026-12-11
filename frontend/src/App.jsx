import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  BookOpenText,
  RefreshCw,
  ServerCrash,
  Settings2,
  Sparkles,
  WifiOff,
} from 'lucide-react';
import Sidebar from './components/Sidebar.jsx';
import ChatHeader from './components/ChatHeader.jsx';
import ChatView from './components/ChatView.jsx';
import Composer from './components/Composer.jsx';
import DocumentPanel from './components/DocumentPanel.jsx';
import SettingsModal from './components/SettingsModal.jsx';
import SetupWizard from './components/SetupWizard.jsx';
import { ConfirmDialog } from './components/Modal.jsx';
import { ToastViewport } from './components/Common.jsx';
import {
  askQuestionStream,
  completeSetup,
  deleteConversation,
  deleteDocument,
  fetchConversation,
  fetchConversations,
  fetchHealth,
  fetchSettings,
  fetchSetupStatus,
  formatApiError,
  reindexDocument,
  renameConversation,
  skipSetup,
} from './api.js';
import { useDocuments } from './hooks/useDocuments.js';
import { usePolling } from './hooks/usePolling.js';
import { isProcessing, titleFromQuestion } from './utils.js';

function BootScreen({ error, onRetry }) {
  return (
    <div className="boot-screen">
      <div className={`boot-card ${error ? 'boot-error' : ''}`}>
        <span className="boot-logo">
          {error ? <ServerCrash /> : <BookOpenText />}
        </span>
        <p className="eyebrow">Local RAG Document Assistant</p>
        <h1>{error ? 'The local backend could not start' : 'Starting your private workspace'}</h1>
        {error ? (
          <>
            <p className="boot-message">{formatApiError(error)}</p>
            <p className="boot-help">
              Make sure the launcher window is still open and Ollama is installed. If the problem
              continues, restart the application from the launcher.
            </p>
            <button type="button" className="button primary" onClick={onRetry}>
              <RefreshCw /> Try again
            </button>
          </>
        ) : (
          <>
            <p className="boot-message">
              Checking the database, vector index and local AI components.
            </p>
            <div className="boot-progress" aria-hidden="true">
              <span />
            </div>
          </>
        )}
        <div className="boot-privacy">
          <Sparkles /> No cloud services are contacted during normal use.
        </div>
      </div>
    </div>
  );
}

export default function App() {
  const [bootState, setBootState] = useState('loading');
  const [bootError, setBootError] = useState(null);
  const [setupStatus, setSetupStatus] = useState(null);
  const [setupOpen, setSetupOpen] = useState(false);
  const [setupLoading, setSetupLoading] = useState(false);
  const [setupError, setSetupError] = useState(null);
  const [settingsData, setSettingsData] = useState(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [conversations, setConversations] = useState([]);
  const [activeId, setActiveId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState(null);
  const [draft, setDraft] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [streamQuestion, setStreamQuestion] = useState('');
  const [scopeAll, setScopeAll] = useState(true);
  const [selectedIds, setSelectedIds] = useState([]);
  const [docPanelOpen, setDocPanelOpen] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [toasts, setToasts] = useState([]);
  const [confirm, setConfirm] = useState(null);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const abortRef = useRef(null);
  const streamIdRef = useRef(0);
  const toastCounter = useRef(0);

  const notify = useCallback((message, type = 'info') => {
    if (!message) return;
    const id = ++toastCounter.current;
    setToasts((current) => [...current.slice(-3), { id, message, type }]);
    window.setTimeout(() => {
      setToasts((current) => current.filter((toast) => toast.id !== id));
    }, 5_500);
  }, []);

  const dismissToast = useCallback((id) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const refreshConversations = useCallback(async () => {
    try {
      const list = await fetchConversations();
      setConversations(list.filter((conversation) => conversation.message_count > 0));
      setHistoryError(null);
      return list;
    } catch (error) {
      setHistoryError(error);
      return [];
    }
  }, []);

  const refreshSetup = useCallback(async () => {
    setSetupLoading(true);
    setSetupError(null);
    try {
      const status = await fetchSetupStatus();
      setSetupStatus(status);
      return status;
    } catch (error) {
      setSetupError(error);
      throw error;
    } finally {
      setSetupLoading(false);
    }
  }, []);

  const applySettings = useCallback((data) => {
    setSettingsData(data);
    const theme = data?.settings?.theme;
    if (theme === 'light' || theme === 'dark') {
      document.documentElement.dataset.theme = theme;
      const meta = document.querySelector('meta[name="theme-color"]');
      if (meta) meta.setAttribute('content', theme === 'light' ? '#f4f6fb' : '#0b1020');
    }
  }, []);

  const bootstrap = useCallback(async () => {
    setBootState('loading');
    setBootError(null);
    try {
      const [status, settings] = await Promise.all([fetchSetupStatus(), fetchSettings()]);
      setSetupStatus(status);
      setSettingsOpen(false);
      applySettings(settings);
      await refreshConversations();
      setBootState('ready');
      setSetupOpen(!status.setup_completed);
    } catch (error) {
      setBootError(error);
      setBootState('error');
    }
  }, [applySettings, refreshConversations]);

  useEffect(() => {
    bootstrap();
  }, [bootstrap]);

  const docsEnabled = bootState === 'ready';
  const {
    documents,
    loading: docsLoading,
    error: docsError,
    refresh: refreshDocuments,
  } = useDocuments(docsEnabled);
  const healthPolling = usePolling(fetchHealth, 20_000, bootState === 'ready');
  const health = healthPolling.data;
  const healthError = healthPolling.error;

  const readyDocuments = useMemo(
    () => documents.filter((document) => document.status === 'ready'),
    [documents],
  );
  const processingCount = useMemo(
    () => documents.filter(isProcessing).length,
    [documents],
  );

  useEffect(() => {
    if (scopeAll) return;
    const readyIds = new Set(readyDocuments.map((document) => document.id));
    const next = selectedIds.filter((id) => readyIds.has(id));
    if (next.length !== selectedIds.length) {
      setSelectedIds(next);
      if (next.length === 0) setScopeAll(true);
    }
  }, [readyDocuments, scopeAll, selectedIds]);

  const activeConversation = useMemo(
    () => conversations.find((conversation) => conversation.id === activeId) || null,
    [activeId, conversations],
  );

  const settings = settingsData?.settings || {};
  const model = settings.generation_model || 'qwen2.5:1.5b';

  const engineReady = useMemo(() => {
    if (health?.components) {
      return (
        health.components.ollama?.status === 'ok' &&
        health.components.models?.status === 'ok'
      );
    }
    if (setupStatus) {
      return Boolean(
        setupStatus.ollama?.running &&
          setupStatus.models?.generation?.installed &&
          setupStatus.models?.embedding?.installed,
      );
    }
    return false;
  }, [health, setupStatus]);

  const cancelStream = useCallback(() => {
    streamIdRef.current += 1;
    abortRef.current?.abort();
    abortRef.current = null;
    setStreaming(false);
    setStreamQuestion('');
  }, []);

  const selectConversation = useCallback(
    async (conversationId) => {
      cancelStream();
      setSidebarOpen(false);
      setActiveId(conversationId);
      setHistoryLoading(true);
      setHistoryError(null);
      try {
        const detail = await fetchConversation(conversationId);
        setMessages(detail.messages);
        setConversations((current) =>
          current.map((conversation) =>
            conversation.id === conversationId ? detail.conversation : conversation,
          ),
        );
        const stored = detail.conversation.document_ids || [];
        if (stored.length) {
          setScopeAll(false);
          setSelectedIds(stored);
        } else {
          setScopeAll(true);
          setSelectedIds([]);
        }
      } catch (error) {
        setHistoryError(error);
        notify(formatApiError(error), 'error');
      } finally {
        setHistoryLoading(false);
      }
    },
    [cancelStream, notify],
  );

  const newConversation = useCallback(() => {
    cancelStream();
    setActiveId(null);
    setMessages([]);
    setHistoryLoading(false);
    setHistoryError(null);
    setDraft('');
    setSidebarOpen(false);
  }, [cancelStream]);

  const handleSend = useCallback(
    async (question) => {
      if (streaming || historyLoading) return;
      if (!readyDocuments.length) {
        notify('Add at least one document before asking a question.', 'warning');
        setDocPanelOpen(true);
        return;
      }
      if (!engineReady) {
        notify('Finish setup to enable local AI answers.', 'warning');
        setSetupOpen(true);
        refreshSetup().catch(() => {});
        return;
      }

      const sentAt = new Date().toISOString();
      const tempUserId = `temp-user-${Date.now()}`;
      const tempAssistantId = `temp-assistant-${Date.now()}`;
      const previousConversationId = activeId;
      const knownIds = new Set(readyDocuments.map((document) => document.id));
      const scopedIds = scopeAll ? [] : selectedIds.filter((id) => knownIds.has(id));

      setMessages((current) => [
        ...current,
        {
          id: tempUserId,
          role: 'user',
          content: question,
          sources: [],
          created_at: sentAt,
        },
        {
          id: tempAssistantId,
          role: 'assistant',
          content: '',
          sources: [],
          model,
          created_at: sentAt,
          pending: true,
        },
      ]);
      setDraft('');
      setStreaming(true);
      setStreamQuestion(question);

      const controller = new AbortController();
      abortRef.current = controller;
      const requestId = ++streamIdRef.current;
      let completed = false;
      let createdConversationId = null;

      try {
        await askQuestionStream(
          {
            question,
            conversationId: previousConversationId,
            documentIds: scopedIds,
          },
          {
            signal: controller.signal,
            onEvent: (event, data) => {
              if (streamIdRef.current !== requestId) return;
              if (event === 'meta') {
                if (!previousConversationId && data.conversation_id) {
                  createdConversationId = data.conversation_id;
                  setActiveId(data.conversation_id);
                }
                setMessages((current) =>
                  current.map((message) =>
                    message.id === tempAssistantId
                      ? {
                          ...message,
                          sources: data.sources || [],
                          model: data.model || model,
                          pending: true,
                        }
                      : message,
                  ),
                );
              } else if (event === 'token') {
                setMessages((current) =>
                  current.map((message) =>
                    message.id === tempAssistantId
                      ? { ...message, content: `${message.content || ''}${data.token || ''}` }
                      : message,
                  ),
                );
              } else if (event === 'done') {
                completed = true;
                setActiveId(data.conversation_id);
                setMessages((current) =>
                  current.map((message) => {
                    if (message.id === tempAssistantId) {
                      return data.assistant_message
                        ? { ...data.assistant_message, pending: false }
                        : {
                            ...message,
                            content: data.answer || message.content,
                            sources: data.sources || message.sources,
                            pending: false,
                            error: null,
                          };
                    }
                    if (message.id === tempUserId && data.user_message) {
                      return data.user_message;
                    }
                    return message;
                  }),
                );
              } else if (event === 'error') {
                const messageText =
                  data?.message || 'The answer could not be generated. Please retry.';
                setMessages((current) =>
                  current.map((message) =>
                    message.id === tempAssistantId
                      ? { ...message, pending: false, error: messageText }
                      : message,
                  ),
                );
                notify(messageText, 'error');
                if (createdConversationId) {
                  setActiveId((current) =>
                    current === createdConversationId ? null : current,
                  );
                }
              }
            },
          },
        );
      } catch (error) {
        if (streamIdRef.current !== requestId) {
          // A newer request (or a conversation switch) superseded this one.
        } else if (error.name === 'AbortError') {
          setMessages((current) =>
            current.map((message) =>
              message.id === tempAssistantId
                ? { ...message, pending: false, stopped: true, error: null }
                : message,
            ),
          );
          if (createdConversationId && !completed) {
            // The server may have created an empty conversation before the
            // disconnect. Hide it from the active view; empty rows are filtered
            // out of the sidebar.
            setActiveId((current) => (current === createdConversationId ? null : current));
          }
        } else {
          const messageText = formatApiError(error);
          setMessages((current) =>
            current.map((message) =>
              message.id === tempAssistantId
                ? { ...message, pending: false, error: messageText }
                : message,
            ),
          );
          notify(messageText, 'error');
        }
      } finally {
        if (streamIdRef.current === requestId) {
          setStreaming(false);
          setStreamQuestion('');
          if (abortRef.current === controller) abortRef.current = null;
          refreshConversations();
        }
      }
    },
    [
      activeId,
      engineReady,
      historyLoading,
      model,
      notify,
      readyDocuments,
      refreshConversations,
      refreshSetup,
      scopeAll,
      selectedIds,
      streaming,
    ],
  );

  const stopStreaming = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  const openDocuments = useCallback(() => {
    setSidebarOpen(false);
    setDocPanelOpen(true);
  }, []);

  const openSetup = useCallback(() => {
    setSetupOpen(true);
    refreshSetup().catch(() => {});
  }, [refreshSetup]);

  const changeScopeAll = useCallback(
    (value) => {
      if (value) {
        setScopeAll(true);
        setSelectedIds([]);
      } else {
        if (!readyDocuments.length) {
          notify('Upload and index a document first.', 'warning');
          return;
        }
        setScopeAll(false);
        setSelectedIds(readyDocuments.map((document) => document.id));
      }
    },
    [notify, readyDocuments],
  );

  const toggleSelected = useCallback(
    (documentId) => {
      if (scopeAll) return;
      if (selectedIds.includes(documentId)) {
        if (selectedIds.length === 1) {
          notify('Keep at least one document selected, or switch to All documents.', 'warning');
          return;
        }
        setSelectedIds(selectedIds.filter((id) => id !== documentId));
      } else {
        setSelectedIds([...selectedIds, documentId]);
      }
    },
    [notify, scopeAll, selectedIds],
  );

  const selectAllReady = useCallback(() => {
    setScopeAll(false);
    setSelectedIds(readyDocuments.map((document) => document.id));
  }, [readyDocuments]);

  const handleRename = useCallback(
    async (conversationId, title) => {
      try {
        const updated = await renameConversation(conversationId, title);
        setConversations((current) =>
          current.map((conversation) =>
            conversation.id === conversationId ? { ...conversation, ...updated } : conversation,
          ),
        );
      } catch (error) {
        notify(formatApiError(error), 'error');
      }
    },
    [notify],
  );

  const requestDeleteConversation = useCallback((conversation) => {
    setConfirm({
      kind: 'conversation',
      title: 'Delete conversation?',
      message: `“${conversation.title}” and all of its messages will be permanently deleted. Your documents are not affected.`,
      confirmLabel: 'Delete conversation',
      payload: conversation,
    });
  }, []);

  const requestDeleteDocument = useCallback((document) => {
    setConfirm({
      kind: 'document',
      title: 'Delete document?',
      message: `“${document.filename}” will be removed from your library along with its indexed chunks and citations. This cannot be undone.`,
      confirmLabel: 'Delete document',
      payload: document,
    });
  }, []);

  const handleReindex = useCallback(
    async (document) => {
      try {
        await reindexDocument(document.id);
        notify(`Re-indexing “${document.filename}”…`, 'info');
        refreshDocuments({ silent: true });
      } catch (error) {
        notify(formatApiError(error), 'error');
      }
    },
    [notify, refreshDocuments],
  );

  const confirmAction = useCallback(async () => {
    if (!confirm) return;
    setConfirmBusy(true);
    try {
      if (confirm.kind === 'conversation') {
        const conversation = confirm.payload;
        if (activeId === conversation.id) {
          cancelStream();
          setActiveId(null);
          setMessages([]);
        }
        await deleteConversation(conversation.id);
        setConversations((current) =>
          current.filter((item) => item.id !== conversation.id),
        );
        notify('Conversation deleted.', 'success');
      } else if (confirm.kind === 'document') {
        const document = confirm.payload;
        await deleteDocument(document.id);
        notify(`“${document.filename}” deleted.`, 'success');
        await refreshDocuments({ silent: true });
      }
      setConfirm(null);
    } catch (error) {
      notify(formatApiError(error), 'error');
    } finally {
      setConfirmBusy(false);
    }
  }, [activeId, cancelStream, confirm, notify, refreshDocuments]);

  const closeSetup = useCallback(() => {
    setSetupOpen(false);
  }, []);

  const handleSetupComplete = useCallback(
    async (verify) => {
      const result = await completeSetup(verify);
      setSetupOpen(false);
      refreshSetup().catch(() => {});
      fetchSettings()
        .then((data) => applySettings(data))
        .catch(() => {});
      return result;
    },
    [applySettings, refreshSetup],
  );

  const handleSkipSetup = useCallback(async () => {
    await skipSetup();
    setSetupOpen(false);
    try {
      const status = await fetchSetupStatus();
      setSetupStatus(status);
    } catch {
      // The app remains usable; health polling will surface backend trouble.
    }
  }, []);

  const handleSettingsSaved = useCallback(
    (data) => {
      applySettings(data);
      refreshSetup().catch(() => {});
    },
    [applySettings, refreshSetup],
  );

  const activeTitle =
    activeConversation?.title ||
    (streaming && streamQuestion ? titleFromQuestion(streamQuestion) : 'New conversation');

  const engineBanner = useMemo(() => {
    if (bootState !== 'ready' || !setupStatus?.setup_completed) return null;
    if (!engineReady) {
      return {
        title: 'The local AI engine is not ready',
        message:
          'Ollama is stopped or one of the required models is missing. Answers are disabled until setup is finished.',
        action: 'Open setup',
      };
    }
    return null;
  }, [bootState, engineReady, setupStatus]);

  if (bootState !== 'ready') {
    return (
      <BootScreen
        error={bootState === 'error' ? bootError : null}
        onRetry={bootstrap}
      />
    );
  }

  return (
    <div className="app-shell">
      <Sidebar
        conversations={conversations}
        activeId={activeId}
        onSelect={selectConversation}
        onNew={newConversation}
        onRename={handleRename}
        onDelete={requestDeleteConversation}
        onOpenDocs={openDocuments}
        onOpenSettings={() => setSettingsOpen(true)}
        onOpenSetup={openSetup}
        readyCount={readyDocuments.length}
        processingCount={processingCount}
        health={health}
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        version={health?.version || '1.0.0'}
      />

      <main className="chat-main">
        <ChatHeader
          title={activeTitle}
          model={model}
          readyCount={readyDocuments.length}
          scopeAll={scopeAll}
          selectedCount={selectedIds.length}
          health={health}
          healthError={healthError}
          onOpenSidebar={() => setSidebarOpen(true)}
          onOpenDocs={openDocuments}
          onOpenSettings={() => setSettingsOpen(true)}
          onOpenSetup={openSetup}
          onNewChat={newConversation}
        />

        <div className="banner-stack">
          {healthError && (
            <div className="engine-banner backend">
              <WifiOff />
              <div>
                <strong>Lost contact with the local backend</strong>
                <p>Health checks are failing. The server may still be starting or may have stopped.</p>
              </div>
              <button type="button" className="button ghost small" onClick={() => window.location.reload()}>
                <RefreshCw /> Reload
              </button>
            </div>
          )}
          {engineBanner && !healthError && (
            <div className="engine-banner">
              <AlertTriangle />
              <div>
                <strong>{engineBanner.title}</strong>
                <p>{engineBanner.message}</p>
              </div>
              <button type="button" className="button ghost small" onClick={openSetup}>
                <Settings2 /> {engineBanner.action}
              </button>
            </div>
          )}
          {historyError && (
            <div className="engine-banner subtle">
              <AlertTriangle />
              <div>
                <strong>Chat history could not be refreshed</strong>
                <p>{formatApiError(historyError)}</p>
              </div>
              <button
                type="button"
                className="button ghost small"
                onClick={() => refreshConversations()}
              >
                <RefreshCw /> Retry
              </button>
            </div>
          )}
        </div>

        <ChatView
          messages={messages}
          streaming={streaming}
          loadingHistory={historyLoading}
          readyDocs={readyDocuments}
          allDocuments={documents}
          scopeAll={scopeAll}
          selectedIds={selectedIds}
          onSuggestion={handleSend}
          onOpenDocuments={openDocuments}
          onNotify={notify}
        />

        <Composer
          value={draft}
          onChange={setDraft}
          onSend={handleSend}
          onStop={stopStreaming}
          streaming={streaming}
          readyCount={readyDocuments.length}
          scopeAll={scopeAll}
          selectedCount={selectedIds.length}
          onOpenDocs={openDocuments}
          disabled={historyLoading}
          engineReady={engineReady}
        />
      </main>

      <DocumentPanel
        open={docPanelOpen}
        onClose={() => setDocPanelOpen(false)}
        documents={documents}
        loading={docsLoading}
        loadError={docsError}
        onRefresh={refreshDocuments}
        scopeAll={scopeAll}
        onScopeAllChange={changeScopeAll}
        selectedIds={selectedIds}
        onToggleSelected={toggleSelected}
        onSelectAll={selectAllReady}
        onNotify={notify}
        maxUploadMb={settingsData?.options?.max_upload_mb || 25}
        onDocumentDeleted={requestDeleteDocument}
        onDocumentReindexed={handleReindex}
      />

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        data={settingsData}
        onSaved={handleSettingsSaved}
        onOpenSetup={openSetup}
        notify={notify}
      />

      <SetupWizard
        open={setupOpen}
        status={setupStatus}
        loading={setupLoading}
        error={setupError}
        onRefresh={refreshSetup}
        onComplete={handleSetupComplete}
        onSkip={handleSkipSetup}
        onClose={setupStatus?.setup_completed ? closeSetup : undefined}
        notify={notify}
      />

      <ConfirmDialog
        open={Boolean(confirm)}
        title={confirm?.title || 'Confirm'}
        message={confirm?.message || ''}
        confirmLabel={confirm?.confirmLabel || 'Delete'}
        danger
        busy={confirmBusy}
        onCancel={() => {
          if (!confirmBusy) setConfirm(null);
        }}
        onConfirm={confirmAction}
      />

      <ToastViewport toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
