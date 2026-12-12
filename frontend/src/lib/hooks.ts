import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorMessage } from "./api";

/** Fetch JSON from the API with loading / error state and optional polling. */
export function useApi<T>(url: string | null, opts: { poll?: number | ((data: T | null) => number | false) } = {}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(!!url);
  const dataRef = useRef<T | null>(null);
  const pollRef = useRef(opts.poll);
  pollRef.current = opts.poll;

  const load = useCallback(async (silent = false) => {
    if (!url) return;
    if (!silent) setLoading(true);
    try {
      const r = await api.get<T>(url);
      dataRef.current = r.data;
      setData(r.data);
      setError(null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [url]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const tick = async (first: boolean) => {
      await load(!first);
      if (stopped) return;
      const p = pollRef.current;
      const interval = typeof p === "function" ? p(dataRef.current) : p;
      if (interval) timer = setTimeout(() => void tick(false), interval);
    };
    void tick(true);
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
    };
  }, [load]);

  return { data, error, loading, reload: () => load(true), setData };
}
