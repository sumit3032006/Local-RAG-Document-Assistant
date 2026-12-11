import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchDocuments } from '../api.js';
import { isProcessing } from '../utils.js';

/**
 * Loads the document library and keeps processing statuses fresh. Polling is
 * faster while a document is being indexed and backs off once everything is
 * settled.
 */
export function useDocuments(enabled = true) {
  const [documents, setDocuments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const documentsRef = useRef(documents);
  const inFlight = useRef(false);

  documentsRef.current = documents;

  const refresh = useCallback(async ({ silent = false } = {}) => {
    if (inFlight.current) return documentsRef.current;
    inFlight.current = true;
    if (!silent) setLoading(true);
    try {
      const data = await fetchDocuments();
      setDocuments(data.documents);
      setError(null);
      return data.documents;
    } catch (err) {
      setError(err);
      return documentsRef.current;
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!enabled) return undefined;
    refresh();
    return undefined;
  }, [enabled, refresh]);

  useEffect(() => {
    if (!enabled) return undefined;
    const busy = documents.some(isProcessing);
    const interval = window.setInterval(
      () => refresh({ silent: true }),
      busy ? 1_500 : 10_000,
    );
    return () => window.clearInterval(interval);
  }, [documents, enabled, refresh]);

  return { documents, loading, error, refresh, setDocuments };
}
