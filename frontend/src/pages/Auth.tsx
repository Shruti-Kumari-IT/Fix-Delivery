import { LangToggle, t as tx } from "@/lib/i18n";
import { motion } from "framer-motion";
import { ArrowLeft, CheckCircle2, KeyRound, Loader2, Mail } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Logo } from "@/components/common";
import GoogleSignIn from "@/components/GoogleSignIn";
import { Core3D } from "@/three";
import { Button, Field, Input } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";

function AuthShell({ title, subtitle, children, footer }: { title: string; subtitle: string; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-background px-4 py-10">
      <div className="absolute right-4 top-4 z-10"><LangToggle /></div>
      <div className="absolute inset-0">
        <div className="absolute inset-0 bg-[radial-gradient(ellipse_70%_50%_at_50%_0%,rgba(47,107,255,0.22),transparent)]" />
        <motion.div className="absolute -left-20 bottom-0 h-96 w-96 rounded-full bg-violet-600/15 blur-3xl" animate={{ y: [0, -30, 0] }} transition={{ duration: 10, repeat: Infinity }} />
        <div className="grid-bg absolute inset-0 opacity-25 [mask-image:radial-gradient(ellipse_at_center,black,transparent_70%)]" />
        <div className="absolute inset-0 opacity-70"><Core3D /></div>
      </div>
      <motion.div initial={{ opacity: 0, y: 30, rotateX: 25, scale: 0.96 }} animate={{ opacity: 1, y: 0, rotateX: 0, scale: 1 }} transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
        style={{ transformPerspective: 1200 }} className="gradient-border glass depth-shadow relative w-full max-w-md rounded-2xl p-8 shadow-2xl">
        <div className="mb-6 flex justify-center"><Logo /></div>
        <h1 className="text-center font-display text-2xl font-bold">{tx(title)}</h1>
        <p className="mt-1 text-center text-sm text-muted-foreground">{tx(subtitle)}</p>
        <div className="mt-7">{children}</div>
        {footer && <div className="mt-6 text-center text-sm text-muted-foreground">{footer}</div>}
      </motion.div>
    </div>
  );
}

export function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(false);
  const [loading, setLoading] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      await login(email, password, remember);
      toast.success("Welcome back");
      const n = params.get("next");
      nav(n && n.startsWith("/app") ? n : "/app");
    } catch (err) {
      toast.error(errorMessage(err, "Login failed"));
    } finally {
      setLoading(false);
    }
  };
  return (
    <AuthShell title="Sign in" subtitle={params.get("expired") ? "Your session expired. Please sign in again." : "Access your repair dashboard"}
      footer={<>{tx("New to Fix Delivery? ")}<Link to="/register" className="text-primary hover:underline">{tx("Create an account")}</Link></>}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Email" htmlFor="email"><Input id="email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label="Password" htmlFor="password"><Input id="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <div className="flex items-center justify-between">
          <label className="flex cursor-pointer items-center gap-2 text-xs text-muted-foreground">
            <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} className="h-3.5 w-3.5 accent-violet-500" />
            {tx("Keep me signed in on this device")}
          </label>
          <Link to="/forgot-password" className="text-xs text-primary hover:underline">{tx("Forgot password?")}</Link>
        </div>
        <Button type="submit" className="w-full" loading={loading}>{tx("Sign in")}</Button>
        <Link to={`/forgot-password${email ? `?email=${encodeURIComponent(email)}` : ""}`} className="block rounded-md border py-2 text-center text-sm text-primary hover:bg-muted/50">
          {tx("Forgot your password? Reset it here")}
        </Link>
      </form>
      <div className="mt-4"><GoogleSignIn next={params.get("next")} text="signin_with" /></div>
      <p className="mt-3 text-center text-[11px] text-muted-foreground">{tx("By signing in you agree to the")} <Link to="/terms" className="hover:underline">{tx("Terms")}</Link> {tx("and")} <Link to="/privacy" className="hover:underline">{tx("Privacy Policy")}</Link>.</p>
    </AuthShell>
  );
}

export function Register() {
  const { register } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const next = params.get("next");
  const [form, setForm] = useState({ full_name: "", company: "", email: "", password: "" });
  const [loading, setLoading] = useState(false);
  const strong = form.password.length >= 8 && /[A-Za-z]/.test(form.password) && /\d/.test(form.password);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      await register(form);
      toast.success("Account created", { description: `We emailed a 6-digit confirmation code to ${form.email}. Enter it in the yellow bar at the top (check spam too).`, duration: 9000 });
      nav(next && next.startsWith("/app") ? next : "/app/projects?welcome=1");
    } catch (err) {
      toast.error(errorMessage(err, "Registration failed"));
    } finally {
      setLoading(false);
    }
  };
  return (
    <AuthShell title="Create your account" subtitle="Start with the demo project, no API keys needed"
      footer={<>{tx("Already have an account? ")}<Link to={`/login${next ? `?next=${encodeURIComponent(next)}` : ""}`} className="text-primary hover:underline">{tx("Sign in")}</Link></>}>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Full name"><Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
          <Field label="Company"><Input value={form.company} onChange={(e) => setForm({ ...form, company: e.target.value })} /></Field>
        </div>
        <Field label="Work email"><Input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
        <Field label="Password" hint="At least 8 characters with letters and numbers">
          <Input type="password" required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          <div className="mt-2 h-1 overflow-hidden rounded bg-muted">
            <motion.div className={strong ? "h-full bg-emerald-500" : "h-full bg-amber-500"} animate={{ width: `${Math.min(100, form.password.length * 10)}%` }} />
          </div>
        </Field>
        <p className="text-xs text-muted-foreground">{tx("By creating an account you agree to the")} <Link to="/terms" target="_blank" className="text-primary hover:underline">{tx("Terms of Service")}</Link> {tx("and")} <Link to="/privacy" target="_blank" className="text-primary hover:underline">{tx("Privacy Policy")}</Link>.</p>
        <Button type="submit" className="w-full" loading={loading} disabled={!strong}>{tx("Create account")}</Button>
      </form>
      <div className="mt-4"><GoogleSignIn next={next} text="signup_with" /></div>
    </AuthShell>
  );
}

export function ForgotPassword() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const [email, setEmail] = useState(params.get("email") ?? "");
  const [sent, setSent] = useState(false);
  const [devToken, setDevToken] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [pw, setPw] = useState("");
  const [loading, setLoading] = useState(false);
  const send = async (e?: FormEvent) => {
    e?.preventDefault();
    setLoading(true);
    try {
      const r = await api.post("/api/auth/forgot-password", { email });
      setSent(true);
      setDevToken(r.data.dev_reset_token ?? null);
      toast.success("If this email is registered, a 6-digit code is on its way");
    } catch (err) { toast.error(errorMessage(err)); } finally { setLoading(false); }
  };
  const reset = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      await api.post("/api/auth/reset-password", { email, code, new_password: pw });
      toast.success("Password updated. Please sign in with your new password.");
      nav(`/login`);
    } catch (err) { toast.error(errorMessage(err)); } finally { setLoading(false); }
  };
  const strong = pw.length >= 8 && /[A-Za-z]/.test(pw) && /\d/.test(pw);
  return (
    <AuthShell title="Forgot your password?" subtitle={sent ? "Enter the 6-digit code from your email" : "We'll email you a 6-digit reset code"}
      footer={<Link to="/login" className="inline-flex items-center gap-1 text-primary hover:underline"><ArrowLeft className="h-3 w-3" />{tx("Back to sign in")}</Link>}>
      {!sent ? (
        <form onSubmit={send} className="space-y-4">
          <Field label="Email"><Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <Button type="submit" className="w-full" loading={loading}><Mail className="h-4 w-4" />{tx("Send reset code")}</Button>
        </form>
      ) : (
        <motion.form initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} onSubmit={reset} className="space-y-4">
          <p className="text-center text-sm text-muted-foreground">{tx("We sent a code to ")}<b>{email}</b>{tx(". Check your inbox and spam folder.")}</p>
          <Field label="6-digit code"><Input inputMode="numeric" autoComplete="one-time-code" maxLength={6} required value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} className="text-center font-mono text-lg tracking-[0.5em]" placeholder="••••••" /></Field>
          <Field label="New password" hint="At least 8 characters with letters and numbers"><Input type="password" required value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
          <Button type="submit" className="w-full" loading={loading} disabled={code.length !== 6 || !strong}><KeyRound className="h-4 w-4" />{tx("Set new password")}</Button>
          <button type="button" onClick={() => send()} className="w-full text-xs text-primary hover:underline">{tx("Didn't get it? Send a new code")}</button>
          {devToken && <Link className="block text-center text-xs text-primary hover:underline" to={`/reset-password?token=${encodeURIComponent(devToken)}`}>{tx("Email is not configured: open the reset page directly")}</Link>}
        </motion.form>
      )}
    </AuthShell>
  );
}

export function ResetPassword() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const [pw, setPw] = useState("");
  const [done, setDone] = useState(false);
  const [loading, setLoading] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      await api.post("/api/auth/reset-password", { token: params.get("token"), new_password: pw });
      setDone(true);
      setTimeout(() => nav("/login"), 1500);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };
  return (
    <AuthShell title="Choose a new password" subtitle="Your reset link is valid for 30 minutes">
      {done ? <p className="flex items-center justify-center gap-2 text-emerald-500"><CheckCircle2 className="h-5 w-5" />{tx("Password updated")}</p> : (
        <form onSubmit={submit} className="space-y-4">
          <Field label="New password" hint="At least 8 characters with letters and numbers"><Input type="password" required value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
          <Button type="submit" className="w-full" loading={loading}><KeyRound className="h-4 w-4" />{tx("Update password")}</Button>
        </form>
      )}
    </AuthShell>
  );
}

export function VerifyEmail() {
  const [params] = useSearchParams();
  const [state, setState] = useState<"working" | "ok" | "error">("working");
  const [msg, setMsg] = useState("");
  const { refresh, user } = useAuth();
  const nav = useNavigate();
  const ran = useRef(false);
  useEffect(() => {
    if (ran.current) return;
    ran.current = true;
    api.post("/api/auth/verify-email", { token: params.get("token") })
      .then(async (r) => { setState("ok"); setMsg(r.data.email); await refresh(); setTimeout(() => nav("/app"), 2500); })
      .catch((e) => { setState("error"); setMsg(errorMessage(e)); });
  }, [params, refresh]);
  return (
    <AuthShell title="Email confirmation" subtitle="Fix Delivery account activation">
      <div className="space-y-4 text-center">
        {state === "working" && <Loader2 className="mx-auto h-8 w-8 animate-spin text-electric-400" />}
        {state === "ok" && (<>
          <motion.div initial={{ scale: 0 }} animate={{ scale: 1 }}><CheckCircle2 className="mx-auto h-12 w-12 text-emerald-500" /></motion.div>
          <p className="text-sm">{tx("Thanks! ")}<b>{msg}</b>{tx(" is confirmed. Your account is fully activated. Taking you to your dashboard…")}</p>
          <Link to={user ? "/app" : "/login"}><Button className="w-full">{user ? "Go to dashboard" : "Sign in"}</Button></Link>
        </>)}
        {state === "error" && (<>
          <p className="text-sm text-rose-500">{msg}</p>
          <Link to="/login"><Button variant="outline" className="w-full">{tx("Sign in to request a new link")}</Button></Link>
        </>)}
      </div>
    </AuthShell>
  );
}
