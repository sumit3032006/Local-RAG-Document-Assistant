import {
  AlertTriangle,
  CheckCircle2,
  FileCode2,
  FileText,
  FileType2,
  Info,
  X,
  XCircle,
} from 'lucide-react';

const TYPE_STYLES = {
  pdf: { className: 'file-icon pdf', Icon: FileText, label: 'PDF' },
  docx: { className: 'file-icon docx', Icon: FileType2, label: 'DOCX' },
  txt: { className: 'file-icon txt', Icon: FileText, label: 'TXT' },
  md: { className: 'file-icon md', Icon: FileCode2, label: 'MD' },
};

export default function FileIcon({ type, size = 'md' }) {
  const entry = TYPE_STYLES[type] || {
    className: 'file-icon generic',
    Icon: FileText,
    label: 'FILE',
  };
  const { Icon } = entry;
  return (
    <span className={`${entry.className} file-icon-${size}`} aria-hidden="true">
      <Icon />
      <span className="file-icon-label">{entry.label}</span>
    </span>
  );
}

const TOAST_ICONS = {
  success: CheckCircle2,
  error: XCircle,
  warning: AlertTriangle,
  info: Info,
};

export function ToastViewport({ toasts, onDismiss }) {
  if (!toasts.length) return null;
  return (
    <div className="toast-viewport" role="region" aria-label="Notifications">
      {toasts.map((toast) => {
        const Icon = TOAST_ICONS[toast.type] || Info;
        return (
          <div key={toast.id} className={`toast toast-${toast.type}`} role="status">
            <Icon className="toast-icon" aria-hidden="true" />
            <p>{toast.message}</p>
            <button
              type="button"
              className="icon-button toast-close"
              onClick={() => onDismiss(toast.id)}
              aria-label="Dismiss notification"
            >
              <X />
            </button>
          </div>
        );
      })}
    </div>
  );
}
