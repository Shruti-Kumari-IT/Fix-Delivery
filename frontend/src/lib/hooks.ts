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

  const timerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const aliveRef = useRef(true);

  /** Schedule the next poll if the poll rule asks for one and none is pending. */
  const arm = useCallback(() => {
    if (!aliveRef.current || timerRef.current) return;
    const p = pollRef.current;
    const interval = typeof p === "function" ? p(dataRef.current) : p;
    if (interval) {
      timerRef.current = setTimeout(async () => {
        timerRef.current = undefined;
        await load(true);
        arm();
      }, interval);
    }
  }, [load]);

  useEffect(() => {
    aliveRef.current = true;
    void load(false).then(arm);
    return () => {
      aliveRef.current = false;
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = undefined;
    };
  }, [load, arm]);

  // a manual reload (for example after starting a scan) can turn polling back on
  const reload = useCallback(async () => { await load(true); arm(); }, [load, arm]);

  return { data, error, loading, reload, setData };
}
