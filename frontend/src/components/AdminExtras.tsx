/** Admin tabs: earnings charts, coupons, live support chat and customer reviews. */
import { motion } from "framer-motion";
import { Clock, IndianRupee, Percent, Receipt, Send, Ticket, Wallet } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { cn, formatDate, timeAgo } from "@/lib/utils";
import { StatCard, stagger } from "./common";
import { Stars } from "./ReviewCard";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, EmptyState, Field, Input, Select, Skeleton } from "./ui";

const inr = (v: number) => `₹${Math.round(v).toLocaleString("en-IN")}`;
const tip = { contentStyle: { background: "hsl(var(--card))", border: "1px solid hsl(var(--border))", borderRadius: 10, fontSize: 12 },
  labelStyle: { color: "hsl(var(--muted-foreground))" }, formatter: (v: number, n: string) => [inr(v), n] };
const PIE = ["#2f6bff", "#8b5cf6", "#10b981", "#f59e0b", "#f43f5e"];

interface Earnings {
  total_received: number; gst_included: number; test_payments: number; coupon_discounts: number; outstanding: number; pending_upi_verifications: number;
  by_month: { month: string; fixes: number; subscriptions: number; prepaid: number; test: number }[];
  by_tier: { tier: string; amount: number; count: number }[]; by_plan: { plan: string; name: string; amount: number; count: number }[];
}

export function EarningsTab() {
  const { data, loading } = useApi<Earnings>("/api/billing/admin/earnings", { poll: 30000 });
  const [showTest, setShowTest] = useState(false);
  if (loading || !data) return <Skeleton className="h-96" />;
  const months = data.by_month.map((m) => ({ ...m, label: new Date(m.month + "-01").toLocaleDateString("en-IN", { month: "short", year: "2-digit" }) }));
  const tiers = data.by_tier.map((t) => ({ ...t, name: t.tier[0].toUpperCase() + t.tier.slice(1) }));
  const plans = data.by_plan.filter((p) => p.amount > 0);
  return (
    <div className="space-y-4">
      <motion.div variants={stagger} initial="hidden" animate="show" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <StatCard label="Total received (₹)" value={data.total_received} icon={IndianRupee} tone="emerald" hint="Razorpay + verified UPI" />
        <StatCard label="GST included (₹)" value={Math.round(data.gst_included)} icon={Receipt} tone="violet" hint="Inside the amounts received" />
        <StatCard label="Outstanding (₹)" value={data.outstanding} icon={Clock} tone="amber" hint="Approved fixes not paid yet" />
        <StatCard label="Coupon discounts (₹)" value={data.coupon_discounts} icon={Percent} tone="rose" />
        <StatCard label="UPI to verify" value={data.pending_upi_verifications} icon={Wallet} hint="Approve in Subscriptions & QR" />
      </motion.div>
      <Card>
        <CardHeader className="flex-row items-center justify-between">
          <div><CardTitle>Income by month</CardTitle><CardDescription>Last 12 months, by source</CardDescription></div>
          <label className="flex items-center gap-2 text-xs text-muted-foreground"><input type="checkbox" checked={showTest} onChange={(e) => setShowTest(e.target.checked)} />Show test payments ({inr(data.test_payments)})</label>
        </CardHeader>
        <CardContent className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={months} margin={{ left: 8, right: 8 }}>
              <defs>{[["f", "#2f6bff"], ["s", "#8b5cf6"], ["p", "#10b981"], ["t", "#94a3b8"]].map(([k, c]) => (
                <linearGradient key={k} id={`e${k}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={c} stopOpacity={0.55} /><stop offset="100%" stopColor={c} stopOpacity={0.02} /></linearGradient>))}</defs>
              <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
              <XAxis dataKey="label" tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" />
              <YAxis tickFormatter={(v) => (v >= 1000 ? `${v / 1000}k` : v)} tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" width={40} />
              <Tooltip {...tip} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Area type="monotone" stackId="1" dataKey="fixes" name="Pay-per-fix" stroke="#2f6bff" fill="url(#ef)" strokeWidth={2} />
              <Area type="monotone" stackId="1" dataKey="prepaid" name="Prepaid fixes" stroke="#10b981" fill="url(#ep)" strokeWidth={2} />
              <Area type="monotone" stackId="1" dataKey="subscriptions" name="Subscriptions" stroke="#8b5cf6" fill="url(#es)" strokeWidth={2} />
              {showTest && <Area type="monotone" stackId="1" dataKey="test" name="Test payments" stroke="#94a3b8" fill="url(#et)" strokeWidth={2} />}
            </AreaChart>
          </ResponsiveContainer>
        </CardContent>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Income by delivery tier</CardTitle><CardDescription>Pay-per-fix and prepaid fixes</CardDescription></CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={tiers}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 12 }} stroke="hsl(var(--muted-foreground))" />
                <YAxis tickFormatter={(v) => (v >= 1000 ? `${v / 1000}k` : v)} tick={{ fontSize: 11 }} stroke="hsl(var(--muted-foreground))" width={40} />
                <Tooltip {...tip} cursor={{ fill: "hsl(var(--muted) / .4)" }} />
                <Bar dataKey="amount" name="Income" radius={[8, 8, 0, 0]}>{tiers.map((_, i) => <Cell key={i} fill={PIE[i]} />)}</Bar>
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Income by subscription plan</CardTitle><CardDescription>Fix + Patch and Patch Guard</CardDescription></CardHeader>
          <CardContent className="h-64">
            {plans.length === 0 ? <EmptyState icon={Wallet} title="No subscription income yet" description="Active subscriptions appear here." /> : (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={plans} dataKey="amount" nameKey="name" innerRadius={50} outerRadius={85} paddingAngle={3}>{plans.map((_, i) => <Cell key={i} fill={PIE[(i + 1) % PIE.length]} stroke="none" />)}</Pie>
                  <Tooltip {...tip} /><Legend wrapperStyle={{ fontSize: 12 }} />
                </PieChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

interface Coupon { id: number; code: string; description: string; percent_off: number; flat_off: number; applies_to: string; max_uses: number; used_count: number; active: boolean; expires_at: string | null }

export function CouponsTab() {
  const { data, loading, reload } = useApi<Coupon[]>("/api/billing/admin/coupons");
  const empty = { code: "", description: "", percent_off: 10, flat_off: 0, applies_to: "all", max_uses: 0, expires_at: "" };
  const [f, setF] = useState(empty);
  const [busy, setBusy] = useState(false);
  const create = async () => {
    setBusy(true);
    try {
      await api.post("/api/billing/admin/coupons", { ...f, expires_at: f.expires_at ? new Date(f.expires_at + "T23:59:59").toISOString() : null });
      toast.success(`Coupon ${f.code.toUpperCase()} created`); setF(empty); void reload();
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };
  const toggle = async (c: Coupon) => {
    try { await api.post(`/api/billing/admin/coupons/${c.id}/toggle`); void reload(); } catch (e) { toast.error(errorMessage(e)); }
  };
  return (
    <div className="grid gap-4 lg:grid-cols-[380px_1fr]">
      <Card>
        <CardHeader><CardTitle className="flex items-center gap-2"><Ticket className="h-4 w-4" />New coupon</CardTitle><CardDescription>Customers enter it at checkout.</CardDescription></CardHeader>
        <CardContent className="space-y-3">
          <Field label="Code"><Input value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase().replace(/[^A-Z0-9_-]/g, "") })} placeholder="DIWALI25" /></Field>
          <Field label="Description"><Input value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} placeholder="Festival offer: 25% off" /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Percent off"><Input type="number" min={0} max={100} value={f.percent_off} onChange={(e) => setF({ ...f, percent_off: Math.max(0, Math.min(100, +e.target.value || 0)) })} /></Field>
            <Field label="Flat ₹ off"><Input type="number" min={0} value={f.flat_off} onChange={(e) => setF({ ...f, flat_off: Math.max(0, +e.target.value || 0) })} /></Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Valid for"><Select value={f.applies_to} onChange={(e) => setF({ ...f, applies_to: e.target.value })}>
              <option value="all">Everything</option><option value="fixes">Fixes only</option><option value="subscriptions">Subscriptions only</option></Select></Field>
            <Field label="Max uses (0 = ∞)"><Input type="number" min={0} value={f.max_uses} onChange={(e) => setF({ ...f, max_uses: Math.max(0, +e.target.value || 0) })} /></Field>
          </div>
          <Field label="Expires on (optional)"><Input type="date" value={f.expires_at} onChange={(e) => setF({ ...f, expires_at: e.target.value })} /></Field>
          <Button className="w-full" disabled={f.code.length < 3} loading={busy} onClick={create}>Create coupon</Button>
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle>Coupons</CardTitle></CardHeader>
        <CardContent className="space-y-2">
          {loading ? <Skeleton className="h-32" /> : data?.map((c) => (
            <div key={c.id} className={cn("flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm", !c.active && "opacity-60")}>
              <span className="rounded-md border border-dashed border-electric-500/50 bg-electric-500/10 px-2 py-1 font-mono font-bold text-electric-400">{c.code}</span>
              <span className="flex-1">{c.description || [c.percent_off && `${c.percent_off}% off`, c.flat_off && `₹${c.flat_off} off`].filter(Boolean).join(" + ")}
                <span className="block text-xs text-muted-foreground">{c.applies_to} · used {c.used_count}{c.max_uses ? ` / ${c.max_uses}` : ""}{c.expires_at ? ` · expires ${formatDate(c.expires_at)}` : ""}</span></span>
              <Badge tone={c.active ? "success" : "neutral"}>{c.active ? "active" : "paused"}</Badge>
              <Button size="sm" variant="outline" onClick={() => toggle(c)}>{c.active ? "Pause" : "Activate"}</Button>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}

interface Thread { user_id: number; email: string; name: string; unread: number; last: { body: string; sender: string; created_at: string } }
interface Msg { id: number; sender: "customer" | "admin" | "bot"; body: string; created_at: string }

export function SupportTab() {
  const threads = useApi<Thread[]>("/api/admin/support/threads", { poll: 6000 });
  const [sel, setSel] = useState<number | null>(null);
  const msgs = useApi<Msg[]>(sel ? `/api/admin/support/threads/${sel}` : null, { poll: 4000 });
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { if (!sel && threads.data?.length) setSel(threads.data[0].user_id); }, [threads.data, sel]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs.data?.length]);
  const reply = async () => {
    if (!sel || !text.trim()) return;
    setBusy(true);
    try { await api.post(`/api/admin/support/threads/${sel}`, { body: text.trim() }); setText(""); await msgs.reload(); void threads.reload(); }
    catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };
  if (threads.loading) return <Skeleton className="h-96" />;
  if (!threads.data?.length) return <EmptyState icon={Send} title="No support chats yet" description="When customers use the chat bubble, their conversations appear here." />;
  const cur = threads.data.find((t) => t.user_id === sel);
  return (
    <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
      <Card><CardContent className="space-y-1 p-2">
        {threads.data.map((t) => (
          <button key={t.user_id} onClick={() => setSel(t.user_id)}
            className={cn("w-full rounded-lg p-3 text-left text-sm transition", sel === t.user_id ? "nav-3d-active bg-electric-500/10" : "hover:bg-muted/50")}>
            <span className="flex items-center gap-2"><b className="flex-1 truncate">{t.name || t.email}</b>
              {t.unread > 0 && <span className="rounded-full bg-rose-500 px-1.5 text-[11px] font-bold text-white">{t.unread}</span>}</span>
            <span className="block truncate text-xs text-muted-foreground">{t.last.sender === "admin" ? "You: " : t.last.sender === "bot" ? "Assistant: " : ""}{t.last.body}</span>
            <span className="text-[10px] text-muted-foreground">{timeAgo(t.last.created_at)}</span>
          </button>
        ))}
      </CardContent></Card>
      <Card className="flex h-[560px] flex-col">
        <CardHeader className="border-b py-3"><CardTitle className="text-base">{cur?.name || cur?.email}</CardTitle><CardDescription>{cur?.email}</CardDescription></CardHeader>
        <div className="flex-1 space-y-2 overflow-y-auto p-4 text-sm">
          {msgs.data?.map((m) => (
            <div key={m.id} className={cn("max-w-[75%] whitespace-pre-wrap break-words rounded-2xl px-3 py-2",
              m.sender === "admin" ? "ml-auto rounded-tr-sm bg-gradient-to-r from-electric-500 to-violet-600 text-white" : "rounded-tl-sm bg-muted")}>
              {m.sender === "bot" && <span className="block text-[10px] font-semibold uppercase text-muted-foreground">Assistant (automatic)</span>}
              {m.body}<span className={cn("mt-0.5 block text-[10px]", m.sender === "admin" ? "text-white/70" : "text-muted-foreground")}>{timeAgo(m.created_at)}</span>
            </div>
          ))}
          <div ref={end} />
        </div>
        <div className="flex gap-2 border-t p-3">
          <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Write a reply (the customer is also emailed)…"
            onKeyDown={(e) => e.key === "Enter" && !e.shiftKey && void reply()} aria-label="Reply" />
          <Button loading={busy} disabled={!text.trim()} onClick={reply}><Send className="h-4 w-4" />Send</Button>
        </div>
      </Card>
    </div>
  );
}

interface AdminReview { id: number; job_id: string; rating: number; comment: string; name: string; tier: string; hidden: boolean; created_at: string }

export function ReviewsTab() {
  const { data, loading, reload } = useApi<AdminReview[]>("/api/admin/reviews");
  if (loading) return <Skeleton className="h-60" />;
  if (!data?.length) return <EmptyState icon={Ticket} title="No reviews yet" description="Customers can rate a fix after approving and paying for it. Reviews appear on the home page." />;
  const avg = data.filter((r) => !r.hidden).reduce((a, r) => a + r.rating, 0) / Math.max(1, data.filter((r) => !r.hidden).length);
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3 text-sm"><Stars value={Math.round(avg)} size="h-4 w-4" /><b>{avg.toFixed(1)}</b><span className="text-muted-foreground">average of visible reviews · {data.length} total</span></div>
      {data.map((r) => (
        <Card key={r.id} className={r.hidden ? "opacity-60" : ""}><CardContent className="flex flex-wrap items-center gap-3 pt-5 text-sm">
          <Stars value={r.rating} size="h-4 w-4" />
          <p className="min-w-[200px] flex-1">{r.comment || <span className="text-muted-foreground">(no comment)</span>}
            <span className="block text-xs text-muted-foreground">{r.name} · {r.tier} · {r.job_id} · {formatDate(r.created_at)}</span></p>
          <Badge tone={r.hidden ? "neutral" : "success"}>{r.hidden ? "hidden" : "on home page"}</Badge>
          <Button size="sm" variant="outline" onClick={async () => { try { await api.post(`/api/admin/reviews/${r.id}/toggle`); void reload(); } catch (e) { toast.error(errorMessage(e)); } }}>
            {r.hidden ? "Show" : "Hide"}</Button>
        </CardContent></Card>
      ))}
    </div>
  );
}
