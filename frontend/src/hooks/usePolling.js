import { useEffect, useRef, useState } from 'react';

/**
 * Poll a lightweight async function with backoff. Used for health status so a
 * failed backend never spams the console or blocks the UI.
 */
export function usePolling(fetcher, intervalMs = 20_000, enabled = true) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  useEffect(() => {
    if (!enabled) return undefined;
    let cancelled = false;
    let timer = null;

    const run = async () => {
      try {
        const value = await fetcherRef.current();
        if (!cancelled) {
          setData(value);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) setError(err);
      } finally {
        if (!cancelled) timer = window.setTimeout(run, intervalMs);
      }
    };

    run();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [enabled, intervalMs]);

  return { data, error, setData };
}
