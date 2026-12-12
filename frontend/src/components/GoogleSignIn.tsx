import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import type { SystemInfo } from "@/lib/types";

declare global {
  interface Window { google?: any }
}

let scriptPromise: Promise<void> | null = null;
function loadGsi(): Promise<void> {
  if (window.google?.accounts?.id) return Promise.resolve();
  scriptPromise ??= new Promise((res, rej) => {
    const s = document.createElement("script");
    s.src = "https://accounts.google.com/gsi/client";
    s.async = true;
    s.onload = () => res();
    s.onerror = () => { scriptPromise = null; rej(new Error("Could not load Google sign-in")); };
    document.head.appendChild(s);
  });
  return scriptPromise;
}

/** "Continue with Google" (Google Identity Services). Hidden unless GOOGLE_CLIENT_ID is set on the server. */
export default function GoogleSignIn({ next, text = "continue_with" }: { next?: string | null; text?: "signin_with" | "signup_with" | "continue_with" }) {
  const { data: sys } = useApi<SystemInfo>("/api/system/info");
  const box = useRef<HTMLDivElement>(null);
  const { loginWithToken } = useAuth();
  const nav = useNavigate();
  const [failed, setFailed] = useState(false);
  const clientId = sys?.google_client_id;
  const latest = useRef({ loginWithToken, nav, next });
  latest.current = { loginWithToken, nav, next };

  useEffect(() => {
    if (!clientId || !box.current) return;
    let cancelled = false;
    loadGsi().then(() => {
      if (cancelled || !box.current) return;
      window.google.accounts.id.initialize({
        client_id: clientId,
        callback: async (resp: { credential: string }) => {
          try {
            const r = (await api.post("/api/auth/google", { credential: resp.credential })).data;
            const l = latest.current;
            l.loginWithToken(r.access_token, r.user);
            toast.success(r.created ? "Account created with Google" : "Signed in with Google");
            l.nav(l.next && l.next.startsWith("/app") ? l.next : "/app");
          } catch (e) { toast.error(errorMessage(e, "Google sign-in failed")); }
        },
      });
      window.google.accounts.id.renderButton(box.current, {
        theme: document.documentElement.classList.contains("dark") ? "filled_black" : "outline",
        size: "large", shape: "pill", text, width: Math.min(box.current.offsetWidth || 360, 400),
      });
    }).catch(() => setFailed(true));
    return () => { cancelled = true; };
  }, [clientId, text]);

  if (!clientId) return null;
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3 text-xs text-muted-foreground"><span className="h-px flex-1 bg-border" />or<span className="h-px flex-1 bg-border" /></div>
      <div ref={box} className="flex min-h-[44px] w-full justify-center" />
      {failed && <p className="text-center text-xs text-amber-500">Google sign-in could not load. Check your internet connection.</p>}
    </div>
  );
}
