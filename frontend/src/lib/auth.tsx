import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, clearToken, getToken, setToken } from "./api";
import type { User } from "./types";

interface AuthCtx {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string, remember?: boolean) => Promise<void>;
  register: (data: { email: string; password: string; full_name: string; company: string }) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
  loginWithToken: (token: string, user: User) => void;
}

const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    if (!getToken()) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const r = await api.get<User>("/api/auth/me");
      setUser(r.data);
    } catch {
      clearToken();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Re-check the account when the user returns to the tab (e.g. after confirming the email elsewhere).
  useEffect(() => {
    const onFocus = () => { if (getToken()) void refresh(); };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onFocus);
    const t = setInterval(() => { if (user && !user.email_verified) void refresh(); }, 15000);
    return () => { window.removeEventListener("focus", onFocus); document.removeEventListener("visibilitychange", onFocus); clearInterval(t); };
  }, [refresh, user]);

  const login = async (email: string, password: string, remember = false) => {
    const r = await api.post("/api/auth/login", { email, password });
    setToken(r.data.access_token, remember);
    setUser(r.data.user);
  };

  const register = async (data: { email: string; password: string; full_name: string; company: string }) => {
    const r = await api.post("/api/auth/register", data);
    setToken(r.data.access_token);
    setUser(r.data.user);
  };

  const loginWithToken = (token: string, u: User) => {
    setToken(token);
    setUser(u);
  };

  const logout = async () => {
    try {
      await api.post("/api/auth/logout");
    } catch {
      /* token may already be invalid */
    }
    clearToken();
    setUser(null);
  };

  return <Ctx.Provider value={{ user, loading, login, register, logout, refresh, loginWithToken }}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth outside AuthProvider");
  return c;
}
