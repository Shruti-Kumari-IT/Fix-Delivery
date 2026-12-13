import axios, { AxiosError } from "axios";

export const TOKEN_KEY = "fd-token";

/** Sign-in token: kept for this browser session only, unless the user ticked "Keep me signed in". */
export function getToken(): string | null {
  try { return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY); } catch { return null; }
}
export function setToken(token: string, remember = false) {
  try {
    clearToken();
    (remember ? localStorage : sessionStorage).setItem(TOKEN_KEY, token);
  } catch { /* storage unavailable */ }
}
export function clearToken() {
  try { sessionStorage.removeItem(TOKEN_KEY); localStorage.removeItem(TOKEN_KEY); } catch { /* ignore */ }
}

export const api = axios.create({ baseURL: import.meta.env.VITE_API_URL || "", timeout: 60_000 });

api.interceptors.request.use((config) => {
  const token = getToken();
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  (r) => r,
  (error: AxiosError) => {
    if (error.response?.status === 401 && !error.config?.url?.includes("/auth/login") && !error.config?.url?.includes("/auth/google")) {
      clearToken();
      if (window.location.pathname.startsWith("/app")) window.location.href = "/login?expired=1";
    }
    return Promise.reject(error);
  },
);

export function errorMessage(e: unknown, fallback = "Something went wrong"): string {
  const err = e as AxiosError<{ detail?: unknown }>;
  const detail = err?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    const d = detail[0] as { msg?: string; loc?: string[] };
    return `${d.loc?.slice(-1)[0] ?? "field"}: ${d.msg ?? "invalid"}`;
  }
  if (err?.code === "ERR_NETWORK") return "Cannot reach the Fix Delivery API. Is the backend running on port 8000?";
  return err?.message || fallback;
}

export async function download(url: string, filename: string) {
  const r = await api.get(url, { responseType: "blob" });
  const href = URL.createObjectURL(r.data as Blob);
  const a = document.createElement("a");
  a.href = href;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 2000);
}
