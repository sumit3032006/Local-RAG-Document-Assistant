import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  BrainCircuit,
  Check,
  Cpu,
  Database,
  Moon,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
  Sun,
  Thermometer,
} from 'lucide-react';
import Modal from './Modal.jsx';
import { formatApiError, saveSettings } from '../api.js';

const DEFAULTS = {
  generation_model: 'qwen2.5:1.5b',
  embedding_model: 'nomic-embed-text',
  temperature: 0.2,
  chunk_size: 500,
  chunk_overlap: 80,
  top_k: 4,
  relevance_threshold: 0.25,
  num_ctx: 4096,
  num_predict: 512,
};

function SliderField({ id, label, hint, value, min, max, step, onChange, display }) {
  return (
    <div className="field slider-field">
      <div className="field-label-row">
        <label htmlFor={id}>{label}</label>
        <output htmlFor={id}>{display ?? value}</output>
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
      />
      {hint && <p className="field-hint">{hint}</p>}
    </div>
  );
}

function NumberField({ id, label, hint, value, min, max, step = 1, onChange, suffix }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="number-input">
        <input
          id={id}
          type="number"
          min={min}
          max={max}
          step={step}
          value={value}
          onChange={(event) => onChange(Number(event.target.value))}
        />
        {suffix && <span>{suffix}</span>}
      </div>
      {hint && <p className="field-hint">{hint}</p>}
    </div>
  );
}

export default function SettingsModal({ open, onClose, data, onSaved, onOpenSetup, notify }) {
  const [form, setForm] = useState(DEFAULTS);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open || !data?.settings) return;
    setForm({ ...data.settings });
    setError(null);
  }, [open, data]);

  const options = data?.options || {};
  const limits = options.limits || {};
  const chunkLimit = limits.chunk_size || { min: 100, max: 2000 };
  const overlapLimit = limits.chunk_overlap || { min: 0, max: 500 };
  const topLimit = limits.top_k || { min: 1, max: 12 };
  const thresholdLimit = limits.relevance_threshold || { min: -1, max: 1 };
  const ctxLimit = limits.num_ctx || { min: 1024, max: 8192 };
  const predictLimit = limits.num_predict || { min: 64, max: 2048 };
  const generationModels = options.generation_models || [];

  const validation = useMemo(() => {
    if (form.chunk_overlap >= form.chunk_size) {
      return 'Chunk overlap must be smaller than chunk size.';
    }
    if (form.chunk_size < chunkLimit.min || form.chunk_size > chunkLimit.max) {
      return `Chunk size must be between ${chunkLimit.min} and ${chunkLimit.max}.`;
    }
    return null;
  }, [chunkLimit.max, chunkLimit.min, form.chunk_overlap, form.chunk_size]);

  const update = (key, value) => setForm((current) => ({ ...current, [key]: value }));

  const submit = async (event) => {
    event.preventDefault();
    if (validation) {
      setError(validation);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const payload = {
        generation_model: form.generation_model,
        embedding_model: form.embedding_model,
        temperature: Number(form.temperature),
        chunk_size: Number(form.chunk_size),
        chunk_overlap: Number(form.chunk_overlap),
        top_k: Number(form.top_k),
        relevance_threshold: Number(form.relevance_threshold),
        num_ctx: Number(form.num_ctx),
        num_predict: Number(form.num_predict),
        theme: form.theme,
      };
      const response = await saveSettings(payload);
      onSaved?.(response);
      notify?.('Settings saved.', 'success');
      onClose?.();
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Settings"
      subtitle="Tune retrieval, generation and privacy options."
      size="lg"
      icon={<SlidersHorizontal />}
      dismissible={!saving}
      footer={
        <>
          <span className="settings-footer-note">
            <Cpu /> Changes apply on this PC only.
          </span>
          <button
            type="button"
            className="button ghost"
            onClick={() => setForm((current) => ({ ...DEFAULTS, theme: current.theme }))}
            disabled={saving}
          >
            <RotateCcw /> Restore defaults
          </button>
          <button type="button" className="button ghost" onClick={onClose} disabled={saving}>
            Cancel
          </button>
          <button
            type="submit"
            form="settings-form"
            className="button primary"
            disabled={saving || Boolean(validation)}
          >
            {saving ? <RefreshCw className="spin" /> : <Check />}
            {saving ? 'Saving…' : 'Save settings'}
          </button>
        </>
      }
    >
      <form id="settings-form" className="settings-form" onSubmit={submit}>
        {data?.reindex_required && (
          <div className="settings-alert warning">
            <AlertTriangle />
            <div>
              <strong>Re-indexing required</strong>
              <p>
                The selected embedding model is different from the one used to build your vector
                index. Re-index each document from the library after saving.
              </p>
            </div>
          </div>
        )}

        <section className="settings-section">
          <div className="settings-section-heading">
            <span className="settings-section-icon">
              <BrainCircuit />
            </span>
            <div>
              <h3>AI models</h3>
              <p>Both models run locally through Ollama.</p>
            </div>
          </div>

          <div className="settings-grid">
            <div className="field">
              <label htmlFor="generation-model">Answer model</label>
              <select
                id="generation-model"
                value={form.generation_model}
                onChange={(event) => update('generation_model', event.target.value)}
              >
                {generationModels.map((model) => (
                  <option key={model.value} value={model.value}>
                    {model.label}
                  </option>
                ))}
              </select>
              <p className="field-hint">
                {generationModels.find((model) => model.value === form.generation_model)
                  ?.description || 'Used to write grounded answers.'}
              </p>
            </div>

            <div className="field">
              <label htmlFor="embedding-model">Embedding model</label>
              <input
                id="embedding-model"
                value={form.embedding_model}
                onChange={(event) => update('embedding_model', event.target.value)}
                spellCheck={false}
              />
              <p className="field-hint">
                Converts text to vectors. Changing this requires re-indexing your documents.
              </p>
            </div>
          </div>

          <button
            type="button"
            className="inline-setup-link"
            onClick={() => {
              onClose?.();
              onOpenSetup?.();
            }}
          >
            <RefreshCw />
            {options.fallback_model
              ? `Manage models & setup (fallback: ${options.fallback_model})`
              : 'Manage models & setup'}
          </button>
        </section>

        <section className="settings-section">
          <div className="settings-section-heading">
            <span className="settings-section-icon">
              <Database />
            </span>
            <div>
              <h3>Retrieval</h3>
              <p>Control how much source material is searched and used.</p>
            </div>
          </div>

          <div className="settings-grid two">
            <SliderField
              id="top-k"
              label="Source chunks"
              hint="How many passages are retrieved and given to the model."
              value={Number(form.top_k)}
              min={topLimit.min}
              max={topLimit.max}
              step={1}
              onChange={(value) => update('top_k', value)}
              display={`${form.top_k} chunks`}
            />
            <SliderField
              id="threshold"
              label="Relevance threshold"
              hint="Lower values retrieve more; higher values are stricter."
              value={Number(form.relevance_threshold)}
              min={thresholdLimit.min}
              max={thresholdLimit.max}
              step={0.01}
              onChange={(value) => update('relevance_threshold', value)}
              display={Number(form.relevance_threshold).toFixed(2)}
            />
          </div>
        </section>

        <section className="settings-section">
          <div className="settings-section-heading">
            <span className="settings-section-icon">
              <Thermometer />
            </span>
            <div>
              <h3>Answer generation</h3>
              <p>Lower temperature keeps answers factual and consistent.</p>
            </div>
          </div>

          <div className="settings-grid">
            <SliderField
              id="temperature"
              label="Temperature"
              hint="0 is deterministic. The default 0.2 is best for document Q&A."
              value={Number(form.temperature)}
              min={0}
              max={1.5}
              step={0.05}
              onChange={(value) => update('temperature', value)}
              display={Number(form.temperature).toFixed(2)}
            />
            <SliderField
              id="num-predict"
              label="Maximum answer length"
              hint="Upper bound on generated tokens. Higher values can take longer."
              value={Number(form.num_predict)}
              min={predictLimit.min}
              max={predictLimit.max}
              step={32}
              onChange={(value) => update('num_predict', value)}
              display={`${form.num_predict} tokens`}
            />
          </div>

          <div className="settings-grid two">
            <div className="field">
              <label htmlFor="num-ctx">Context window</label>
              <select
                id="num-ctx"
                value={form.num_ctx}
                onChange={(event) => update('num_ctx', Number(event.target.value))}
              >
                {[2048, 4096, 8192]
                  .filter((value) => value >= ctxLimit.min && value <= ctxLimit.max)
                  .map((value) => (
                    <option key={value} value={value}>
                      {value.toLocaleString()} tokens
                      {value === 4096 ? ' (recommended)' : ''}
                    </option>
                  ))}
              </select>
              <p className="field-hint">
                Larger windows use more memory. 4,096 is the recommended CPU-friendly setting.
              </p>
            </div>
          </div>
        </section>

        <section className="settings-section">
          <div className="settings-section-heading">
            <span className="settings-section-icon">
              <SlidersHorizontal />
            </span>
            <div>
              <h3>Indexing</h3>
              <p>Chunking changes apply to newly indexed and re-indexed documents.</p>
            </div>
          </div>

          <div className="settings-grid two">
            <NumberField
              id="chunk-size"
              label="Chunk size"
              hint={`${chunkLimit.min}–${chunkLimit.max} tokens. 500 works well for most documents.`}
              value={form.chunk_size}
              min={chunkLimit.min}
              max={chunkLimit.max}
              onChange={(value) => update('chunk_size', value)}
              suffix="tokens"
            />
            <NumberField
              id="chunk-overlap"
              label="Chunk overlap"
              hint={`${overlapLimit.min}–${overlapLimit.max} tokens. Must be smaller than chunk size.`}
              value={form.chunk_overlap}
              min={overlapLimit.min}
              max={overlapLimit.max}
              onChange={(value) => update('chunk_overlap', value)}
              suffix="tokens"
            />
          </div>
          {validation && <p className="form-error">{validation}</p>}
          <p className="field-hint">
            To apply a new chunk size to existing files, use “Re-index” in the document library.
          </p>
        </section>

        <section className="settings-section">
          <div className="settings-section-heading">
            <span className="settings-section-icon">{form.theme === 'dark' ? <Moon /> : <Sun />}</span>
            <div>
              <h3>Appearance</h3>
              <p>Choose the interface theme.</p>
            </div>
          </div>
          <div className="theme-options" role="radiogroup" aria-label="Theme">
            <button
              type="button"
              role="radio"
              aria-checked={form.theme === 'dark'}
              className={`theme-option ${form.theme === 'dark' ? 'selected' : ''}`}
              onClick={() => update('theme', 'dark')}
            >
              <Moon />
              <span>
                <strong>Dark</strong>
                <small>Easy on the eyes</small>
              </span>
              {form.theme === 'dark' && <Check className="theme-check" />}
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={form.theme === 'light'}
              className={`theme-option ${form.theme === 'light' ? 'selected' : ''}`}
              onClick={() => update('theme', 'light')}
            >
              <Sun />
              <span>
                <strong>Light</strong>
                <small>Bright workspace</small>
              </span>
              {form.theme === 'light' && <Check className="theme-check" />}
            </button>
          </div>
        </section>

        {error && (
          <div className="settings-alert error" role="alert">
            <AlertTriangle />
            <p>{error}</p>
          </div>
        )}
      </form>
    </Modal>
  );
}
