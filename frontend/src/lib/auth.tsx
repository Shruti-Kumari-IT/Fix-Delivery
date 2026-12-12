import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, TOKEN_KEY } from "./api";
import type { User } from "./types";

interface AuthCtx {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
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
    if (!localStorage.getItem(TOKEN_KEY)) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const r = await api.get<User>("/api/auth/me");
      setUser(r.data);
    } catch {
      localStorage.removeItem(TOKEN_KEY);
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
    const onFocus = () => { if (localStorage.getItem(TOKEN_KEY)) void refresh(); };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onFocus);
    const t = setInterval(() => { if (user && !user.email_verified) void refresh(); }, 15000);
    return () => { window.removeEventListener("focus", onFocus); document.removeEventListener("visibilitychange", onFocus); clearInterval(t); };
  }, [refresh, user]);

  const login = async (email: string, password: string) => {
    const r = await api.post("/api/auth/login", { email, password });
    localStorage.setItem(TOKEN_KEY, r.data.access_token);
    setUser(r.data.user);
  };

  const register = async (data: { email: string; password: string; full_name: string; company: string }) => {
    const r = await api.post("/api/auth/register", data);
    localStorage.setItem(TOKEN_KEY, r.data.access_token);
    setUser(r.data.user);
  };

  const loginWithToken = (token: string, u: User) => {
    localStorage.setItem(TOKEN_KEY, token);
    setUser(u);
  };

  const logout = async () => {
    try {
      await api.post("/api/auth/logout");
    } catch {
      /* token may already be invalid */
    }
    localStorage.removeItem(TOKEN_KEY);
    setUser(null);
  };

  return <Ctx.Provider value={{ user, loading, login, register, logout, refresh, loginWithToken }}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth outside AuthProvider");
  return c;
}
