import { LangToggle, t as tx } from "@/lib/i18n";
import { AnimatePresence, motion } from "framer-motion";
import { Bell, ChevronsLeft, ClipboardCheck, CreditCard, Mail, FolderGit2, LayoutDashboard, ListChecks, LogOut, Menu, Moon, PlusCircle,
  Settings, Shield, ShieldAlert, Sun, Users, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, errorMessage } from "@/lib/api";
import { toast } from "sonner";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useTheme } from "@/lib/theme";
import type { Notification, SystemInfo } from "@/lib/types";
import { cn, timeAgo } from "@/lib/utils";
import { Logo } from "./common";
import SupportChat from "./SupportChat";
import { Backdrop3D, CursorSpotlight, useCardTilt } from "./Tilt";
import { Badge, Button } from "./ui";

const NAV = [
  { to: "/app", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/app/projects", label: "Projects", icon: FolderGit2 },
  { to: "/app/issues/new", label: "Report issue", icon: PlusCircle },
  { to: "/app/jobs", label: "Repair jobs", icon: ListChecks },
  { to: "/app/approvals", label: "Approvals", icon: ClipboardCheck },
  { to: "/app/security", label: "Security & patches", icon: ShieldAlert },
  { to: "/app/billing", label: "Billing", icon: CreditCard },
  { to: "/app/settings", label: "Settings", icon: Settings },
];

function NotificationBell() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const nav = useNavigate();
  const { data, reload } = useApi<{ unread: number; items: Notification[] }>("/api/notifications", { poll: 5000 });
  useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const unread = data?.unread ?? 0;
  const tone = { success: "bg-emerald-400", warning: "bg-amber-400", error: "bg-rose-400", info: "bg-electric-400" } as Record<string, string>;
  return (
    <div className="relative" ref={ref}>
      <Button variant="ghost" size="icon" onClick={() => setOpen((o) => !o)} aria-label="Notifications">
        <motion.span key={unread} animate={unread ? { rotate: [0, -14, 12, -8, 0] } : {}} transition={{ duration: 0.6 }}><Bell className="h-4 w-4" /></motion.span>
        <AnimatePresence>
          {unread > 0 && (
            <motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} exit={{ scale: 0 }}
              className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-gradient-to-r from-electric-500 to-violet-600 px-1 text-[10px] font-bold text-white">
              {unread > 9 ? "9+" : unread}
            </motion.span>
          )}
        </AnimatePresence>
      </Button>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ opacity: 0, y: -6, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -6, scale: 0.98 }}
            className="absolute right-0 z-50 mt-2 w-[360px] max-w-[90vw] overflow-hidden rounded-xl border bg-card shadow-2xl">
            <div className="flex items-center justify-between border-b px-4 py-3">
              <p className="font-display text-sm font-semibold">{tx("Notifications")}</p>
              {unread > 0 && <button className="text-xs text-primary hover:underline" onClick={async () => { await api.post("/api/notifications/read-all"); void reload(); }}>{tx("Mark all read")}</button>}
            </div>
            <div className="scrollbar-thin max-h-[400px] overflow-auto">
              {(data?.items ?? []).length === 0 && <p className="p-6 text-center text-sm text-muted-foreground">{tx("You're all caught up.")}</p>}
              {(data?.items ?? []).map((n, i) => (
                <motion.button key={n.id} initial={{ opacity: 0, x: 8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.03 }}
                  onClick={async () => { await api.post(`/api/notifications/${n.id}/read`); setOpen(false); void reload(); if (n.link) nav(n.link); }}
                  className={cn("flex w-full gap-3 border-b px-4 py-3 text-left transition-colors hover:bg-muted/50", !n.read && "bg-electric-500/[0.04]")}>
                  <span className={cn("mt-1.5 h-2 w-2 shrink-0 rounded-full", tone[n.kind] ?? tone.info, n.read && "opacity-30")} />
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium">{n.title}</span>
                    <span className="line-clamp-2 text-xs text-muted-foreground">{n.message}</span>
                    <span className="mt-0.5 block text-[10px] text-muted-foreground/70">{timeAgo(n.created_at)}</span>
                  </span>
                </motion.button>
              ))}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function SideNav({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  const { user } = useAuth();
  const items = user?.role === "admin" ? [...NAV, { to: "/app/admin", label: "Admin", icon: Users }] : NAV;
  return (
    <nav className="flex flex-col gap-1">
      {items.map((n) => (
        <NavLink key={n.to} to={n.to} end={n.end} onClick={onNavigate}
          className={({ isActive }) => cn("group relative flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors",
            isActive ? "nav-3d-active text-foreground" : "text-muted-foreground hover:translate-x-0.5 hover:text-foreground hover:bg-muted/50")}>
          {({ isActive }) => (
            <>
              {isActive && <motion.span layoutId="nav-active" className="absolute inset-0 rounded-lg border border-electric-500/25 bg-gradient-to-r from-electric-500/15 to-violet-500/10" transition={{ type: "spring", stiffness: 500, damping: 38 }} />}
              {isActive && <motion.span layoutId="nav-bar" className="absolute left-0 top-2 bottom-2 w-0.5 rounded-full bg-electric-400" />}
              <n.icon className={cn("relative h-4 w-4 shrink-0 transition-transform group-hover:scale-110", isActive && "text-electric-400")} />
              {!collapsed && <span className="relative truncate">{tx(n.label)}</span>}
            </>
          )}
        </NavLink>
      ))}
    </nav>
  );
}

function VerifyBanner({ email }: { email: string }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const { refresh } = useAuth();
  const nav = useNavigate();
  const verify = async () => {
    setBusy("verify");
    try {
      await api.post("/api/auth/verify-code", { code });
      toast.success("Email confirmed. Your account is fully activated.");
      await refresh();
      nav("/app");
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(null); }
  };
  return (
    <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }}
      className="relative z-10 flex flex-wrap items-center gap-3 border-b border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-sm text-amber-800 dark:text-amber-200 md:px-8">
      <Mail className="h-4 w-4" />
      <span className="flex-1">{tx("Confirm your email to unlock repairs: enter the 6-digit code we sent to ")}<b>{email}</b>.</span>
      <input value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} inputMode="numeric" placeholder="123456"
        onKeyDown={(e) => e.key === "Enter" && code.length === 6 && verify()}
        className="h-8 w-28 rounded-md border border-amber-500/40 bg-background/70 px-2 text-center font-mono tracking-widest text-foreground" aria-label="Confirmation code" />
      <Button size="sm" disabled={code.length !== 6} loading={busy === "verify"} onClick={verify}>{tx("Confirm")}</Button>
      <Button size="sm" variant="outline" loading={busy === "send"} onClick={async () => {
        setBusy("send");
        try { await api.post("/api/auth/resend-verification"); toast.success(`A new code was sent to ${email}`); }
        catch (e) { toast.error(errorMessage(e)); } finally { setBusy(null); }
      }}>{tx("Resend code")}</Button>
    </motion.div>
  );
}

export default function AppLayout() {
  const { user, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const [collapsed, setCollapsed] = useState(false);
  const [mobile, setMobile] = useState(false);
  const loc = useLocation();
  const nav = useNavigate();
  const { data: sys } = useApi<SystemInfo>("/api/system/info");
  useCardTilt();

  return (
    <div className="min-h-screen bg-background">
      <Backdrop3D />
      <CursorSpotlight />
      {/* Desktop sidebar */}
      <motion.aside animate={{ width: collapsed ? 76 : 256 }} transition={{ type: "spring", stiffness: 300, damping: 34 }}
        className="glass fixed inset-y-0 left-0 z-40 hidden flex-col border-r px-3 py-4 lg:flex">
        <div className="mb-6 flex items-center justify-between px-1">
          <Logo compact={collapsed} />
          <button onClick={() => setCollapsed((c) => !c)} className="rounded-md p-1 text-muted-foreground hover:bg-muted" aria-label="Collapse sidebar">
            <motion.span animate={{ rotate: collapsed ? 180 : 0 }} className="block"><ChevronsLeft className="h-4 w-4" /></motion.span>
          </button>
        </div>
        <SideNav collapsed={collapsed} />
        <div className="mt-auto space-y-3">
          {!collapsed && sys && user?.role === "admin" && (
            <div className="rounded-lg border bg-muted/30 p-3 text-xs">
              <p className="mb-1.5 flex items-center gap-1.5 font-medium"><Shield className="h-3.5 w-3.5 text-electric-400" />{tx("Platform mode")}</p>
              <p className="text-muted-foreground">{tx("AI: ")}{sys.demo_mode ? <span className="text-amber-400">{tx("Built-in engine")}</span> : <span className="text-emerald-400">{tx("Cloud AI · ")}{sys.ai_model}</span>}</p>
              <p className="text-muted-foreground">{tx("Twins: ")}{sys.twin_runner.docker_available && sys.twin_runner.twin_image_present ? <span className="text-emerald-400">{tx("Docker isolated")}</span> : <span className="text-amber-400">{tx("Local sandbox (demo only)")}</span>}</p>
            </div>
          )}
          <div className={cn("flex items-center gap-3 rounded-lg p-2", !collapsed && "border bg-card/50")}>
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-electric-500 to-violet-600 text-xs font-bold text-white">
              {(user?.full_name || user?.email || "?").slice(0, 1).toUpperCase()}
            </div>
            {!collapsed && (
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{user?.full_name || "Account"}</p>
                <p className="truncate text-xs text-muted-foreground">{user?.email}</p>
              </div>
            )}
          </div>
        </div>
      </motion.aside>

      {/* Mobile drawer */}
      <AnimatePresence>
        {mobile && (
          <motion.div className="fixed inset-0 z-50 lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
            <div className="absolute inset-0 bg-navy-950/60 backdrop-blur-sm" onClick={() => setMobile(false)} />
            <motion.aside initial={{ x: -280 }} animate={{ x: 0 }} exit={{ x: -280 }} transition={{ type: "spring", stiffness: 320, damping: 34 }}
              className="absolute inset-y-0 left-0 w-64 border-r bg-card p-4">
              <div className="mb-6 flex items-center justify-between"><Logo /><button onClick={() => setMobile(false)}><X className="h-5 w-5" /></button></div>
              <SideNav collapsed={false} onNavigate={() => setMobile(false)} />
            </motion.aside>
          </motion.div>
        )}
      </AnimatePresence>

      <div className={cn("relative z-10 transition-[padding] duration-300 ease-out", collapsed ? "lg:pl-[76px]" : "lg:pl-64")}>
        <header className="glass sticky top-0 z-30 flex h-16 items-center gap-3 border-b px-4 md:px-8">
          <button className="lg:hidden" onClick={() => setMobile(true)} aria-label="Open menu"><Menu className="h-5 w-5" /></button>
          <div className="hidden text-sm text-muted-foreground md:block">

          </div>
          <div className="ml-auto flex items-center gap-1.5">
            <Button size="sm" className="hidden sm:inline-flex" onClick={() => nav("/app/issues/new")}><PlusCircle className="h-4 w-4" />{tx("Report issue")}</Button>
            <LangToggle />
            <NotificationBell />
            <Button variant="ghost" size="icon" onClick={toggle} aria-label="Toggle theme">
              <AnimatePresence mode="wait">
                <motion.span key={theme} initial={{ rotate: -90, opacity: 0 }} animate={{ rotate: 0, opacity: 1 }} exit={{ rotate: 90, opacity: 0 }}>
                  {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
                </motion.span>
              </AnimatePresence>
            </Button>
            <Button variant="ghost" size="icon" aria-label="Log out" onClick={async () => { await logout(); nav("/login"); }}><LogOut className="h-4 w-4" /></Button>
          </div>
        </header>
        {user && !user.email_verified && <VerifyBanner email={user.email} />}
        <main className="relative mx-auto max-w-[1400px] px-4 py-6 md:px-8 md:py-8">
          {/* Enter-only CSS animation: content can never be left invisible by an interrupted exit. */}
          <div key={loc.pathname} className="page-in">
            <Outlet />
          </div>
        </main>
        {user && user.role !== "admin" && <SupportChat whatsapp={sys?.support.whatsapp} supportEmail={sys?.support.email ?? "shrutipanjiyar8@gmail.com"} />}
        <footer className="px-8 pb-6 text-center text-xs text-muted-foreground">
          {tx("Fix Delivery never changes production without your approval. ")}<Link to="/app/settings" className="text-primary hover:underline">{tx("System status")}</Link>
          <span className="mt-1 block"><Mail className="mr-1 inline h-3 w-3" />{tx("Any query? Contact ")}<b className="text-foreground">{tx("Shruti Kumari")}</b> · <a href="mailto:shrutipanjiyar8@gmail.com" className="text-primary hover:underline">{tx("shrutipanjiyar8@gmail.com")}</a></span>
        </footer>
      </div>
    </div>
  );
}
