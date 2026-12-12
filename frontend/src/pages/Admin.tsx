import { motion } from "framer-motion";
import { Activity, AlertOctagon, Bot, Boxes, FolderGit2, ShieldAlert, Users } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { CouponsTab, EarningsTab, ReviewsTab, SupportTab } from "@/components/AdminExtras";
import { PageHeader, StatCard, stagger } from "@/components/common";
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, ErrorState, Skeleton, StatusBadge, Switch, Tabs } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { JobSummary, Project, ScanSummary, Twin, User } from "@/lib/types";
import { formatDate, timeAgo } from "@/lib/utils";
import { JobTable } from "./Jobs";

type T = "users" | "projects" | "jobs" | "failed" | "twins" | "scans" | "audit" | "ai" | "billing" | "subs" | "earnings" | "coupons" | "support" | "reviews";

export default function Admin() {
  const [tab, setTab] = useState<T>("users");
  const ov = useApi<any>("/api/admin/overview", { poll: 8000 });
  return (
    <div>
      <PageHeader eyebrow="Administration" title="Admin dashboard" description="Platform-wide users, projects, jobs, Error Twins, security reports, audit log and AI usage." />
      {ov.error && <ErrorState message={ov.error} />}
      {ov.data && (
        <motion.div variants={stagger} initial="hidden" animate="show" className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-6">
          <StatCard label="Users" value={ov.data.users} icon={Users} />
          <StatCard label="Projects" value={ov.data.total_projects} icon={FolderGit2} tone="violet" />
          <StatCard label="Active jobs" value={ov.data.investigating} icon={Activity} tone="amber" />
          <StatCard label="Failed jobs" value={ov.data.failed} icon={AlertOctagon} tone="rose" />
          <StatCard label="Live twins" value={ov.data.active_twins} icon={Boxes} tone="emerald" hint={`${ov.data.twins_total} created in total`} />
          <StatCard label="Success rate" value={ov.data.success_rate} icon={Bot} suffix="%" tone="emerald" />
        </motion.div>
      )}
      <Tabs<T> value={tab} onChange={setTab} className="mb-4" tabs={[{ value: "users", label: "Users" }, { value: "projects", label: "Projects" }, { value: "jobs", label: "Repair jobs" },
        { value: "failed", label: "Failed jobs" }, { value: "twins", label: "Error Twins" }, { value: "scans", label: "Security reports" }, { value: "audit", label: "System activity" }, { value: "ai", label: "AI usage" }, { value: "earnings", label: "Earnings" }, { value: "billing", label: "Billing" }, { value: "subs", label: "Subscriptions & QR" }, { value: "coupons", label: "Coupons" }, { value: "support", label: "Support chat" }, { value: "reviews", label: "Reviews" }]} />
      <motion.div key={tab} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
        {tab === "users" && <UsersTab />}
        {tab === "projects" && <ProjectsTab />}
        {tab === "jobs" && <JobsTab />}
        {tab === "failed" && <JobsTab status="FAILED,NEEDS_INVESTIGATION" />}
        {tab === "twins" && <TwinsTab />}
        {tab === "scans" && <ScansTab />}
        {tab === "audit" && <AuditTab />}
        {tab === "ai" && <AITab />}
        {tab === "billing" && <BillingTab />}
        {tab === "subs" && <SubsTab />}
        {tab === "earnings" && <EarningsTab />}
        {tab === "coupons" && <CouponsTab />}
        {tab === "support" && <SupportTab />}
        {tab === "reviews" && <ReviewsTab />}
      </motion.div>
    </div>
  );
}

function Table({ head, rows }: { head: string[]; rows: React.ReactNode[][] }) {
  return (
    <Card className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="bg-muted/40 text-left text-xs uppercase tracking-wider text-muted-foreground"><tr>{head.map((h) => <th key={h} className="whitespace-nowrap p-3">{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i} className="border-t hover:bg-muted/20">{r.map((c, j) => <td key={j} className="p-3 align-top">{c}</td>)}</tr>)}</tbody>
      </table>
      {rows.length === 0 && <p className="p-6 text-center text-sm text-muted-foreground">Nothing yet.</p>}
    </Card>
  );
}

function UsersTab() {
  const { data, loading, reload } = useApi<(User & { projects: number; jobs: number })[]>("/api/admin/users");
  const update = async (id: number, body: object) => {
    try { await api.patch(`/api/admin/users/${id}`, body); toast.success("User updated"); void reload(); } catch (e) { toast.error(errorMessage(e)); }
  };
  if (loading) return <Skeleton className="h-60" />;
  const resend = async (id: number) => {
    try { const r = await api.post(`/api/admin/users/${id}/resend-verification`); toast.success(r.data.already_verified ? "Already confirmed" : `Confirmation email sent to ${r.data.to}`); }
    catch (e) { toast.error(errorMessage(e)); }
  };
  return <Table head={["User", "Role", "Projects", "Jobs", "Joined", "Last login", "Active"]} rows={(data ?? []).map((u) => [
    <div><p className="font-medium">{u.full_name || "-"}</p><p className="text-xs text-muted-foreground">{u.email}</p>
      {u.email_verified ? <Badge tone="success" className="mt-1">email confirmed</Badge> : <button className="mt-1 text-xs text-primary hover:underline" onClick={() => resend(u.id)}>Not confirmed · resend confirmation</button>}</div>,
    <Button size="sm" variant="outline" onClick={() => update(u.id, { role: u.role === "admin" ? "customer" : "admin" })}>{u.role}</Button>,
    u.projects, u.jobs, formatDate(u.created_at), timeAgo(u.last_login_at),
    <Switch checked={u.is_active} onChange={(v) => update(u.id, { is_active: v })} />,
  ])} />;
}

function ProjectsTab() {
  const { data, loading } = useApi<Project[]>("/api/admin/projects");
  if (loading) return <Skeleton className="h-60" />;
  return <Table head={["Project", "Owner", "Source", "Framework", "Files", "Nightly", "Created"]} rows={(data ?? []).map((p) => [
    <span className="font-medium">{p.name}{p.is_demo && <Badge tone="violet" className="ml-2">demo</Badge>}</span>, p.owner_email, p.source_type, p.framework, p.file_count,
    p.nightly_patch_enabled ? <Badge tone="success">on</Badge> : <Badge>off</Badge>, formatDate(p.created_at),
  ])} />;
}

function JobsTab({ status }: { status?: string }) {
  const { data, loading } = useApi<(JobSummary & { error_message?: string })[]>(`/api/admin/jobs${status ? `?status=${status}` : ""}`, { poll: 6000 });
  if (loading) return <Skeleton className="h-60" />;
  if (status) return <Table head={["Job", "Owner", "Status", "Reason", "When"]} rows={(data ?? []).map((j) => [
    <Link className="font-mono text-xs text-primary" to={`/app/jobs/${j.id}`}>{j.id}</Link>, j.owner_email, <StatusBadge status={j.status} />,
    <span className="line-clamp-2 max-w-md text-xs text-muted-foreground">{j.error_message || "-"}</span>, timeAgo(j.created_at)])} />;
  return <JobTable jobs={data ?? []} />;
}

function TwinsTab() {
  const { data, loading } = useApi<Twin[]>("/api/admin/twins", { poll: 4000 });
  if (loading) return <Skeleton className="h-60" />;
  return <Table head={["Twin", "Job", "Runner", "Status", "Network", "Limits", "Mocks", "Created", "Destroyed"]} rows={(data ?? []).map((t) => [
    <span className="font-mono text-xs">{t.twin_id}</span>, <Link className="font-mono text-xs text-primary" to={`/app/jobs/${t.job_id}`}>{t.job_id}</Link>, t.runner,
    <Badge tone={t.status === "ready" ? "processing" : t.status === "destroyed" ? "neutral" : "warning"} pulse={t.status === "ready"}>{t.status}</Badge>,
    <span className="text-xs">{t.network}</span>, <span className="text-xs">{t.cpu_limit} · {t.memory_limit}</span>,
    <span className="text-xs">{t.mocks.map((m) => m.dependency).join(", ") || "-"}</span>, timeAgo(t.created_at), t.destroyed_at ? timeAgo(t.destroyed_at) : "-",
  ])} />;
}

function ScansTab() {
  const { data, loading } = useApi<ScanSummary[]>("/api/admin/security-scans");
  if (loading) return <Skeleton className="h-60" />;
  return <Table head={["Scan", "Project", "Type", "Risk", "Findings", "Tools", "When"]} rows={(data ?? []).map((s) => [
    `#${s.id}`, s.project_name, s.scan_type, <Badge tone={["critical", "high"].includes(s.risk_level) ? "danger" : "neutral"} className="capitalize">{s.risk_level}</Badge>,
    s.counts.total, <span className="text-xs">{s.tools_run.join(", ")}</span>, timeAgo(s.created_at)])} />;
}

function AuditTab() {
  const [securityOnly, setSecurityOnly] = useState(false);
  const { data, loading } = useApi<any[]>(`/api/admin/audit-logs?security_only=${securityOnly}`, { poll: 8000 });
  return (
    <div>
      <label className="mb-3 flex items-center gap-2 text-sm"><Switch checked={securityOnly} onChange={setSecurityOnly} />Security-relevant events only</label>
      {loading ? <Skeleton className="h-60" /> : <Table head={["When", "User", "Action", "Entity", "Details", "IP"]} rows={(data ?? []).map((a) => [
        <span className="whitespace-nowrap text-xs">{formatDate(a.created_at)}</span>, <span className="text-xs">{a.user || "-"}</span>,
        <span className="font-mono text-xs">{a.action}{a.security && <ShieldAlert className="ml-1 inline h-3 w-3 text-amber-500" />}</span>,
        <span className="text-xs">{a.entity_type} {a.entity_id}</span>, <code className="line-clamp-2 max-w-sm text-[11px] text-muted-foreground">{JSON.stringify(a.details)}</code>, <span className="text-xs">{a.ip}</span>])} />}
    </div>
  );
}

function AITab() {
  const { data, loading } = useApi<any>("/api/admin/ai-usage");
  if (loading || !data) return <Skeleton className="h-60" />;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card><CardHeader><CardTitle>By provider</CardTitle></CardHeader><CardContent className="space-y-2">
        <p className="text-sm text-muted-foreground">Total calls: <b className="text-foreground">{data.total_calls}</b> · cloud AI calls: <b className="text-foreground">{data.cloud_ai_calls}</b></p>
        {data.by_provider.map((p: any) => (
          <div key={p.provider} className="rounded-lg border p-3 text-sm">
            <div className="flex items-center gap-2"><b className="capitalize">{p.provider}</b>{p.mock && <Badge tone="warning">mock: no API cost</Badge>}</div>
            <p className="text-xs text-muted-foreground">{p.calls} calls · {p.input_tokens.toLocaleString()} input / {p.output_tokens.toLocaleString()} output tokens · {p.failures} failures</p>
          </div>
        ))}
      </CardContent></Card>
      <Card><CardHeader><CardTitle>By purpose</CardTitle></CardHeader><CardContent className="space-y-2">
        {data.by_purpose.map((p: any) => <div key={p.purpose} className="flex justify-between rounded-lg border p-3 text-sm"><span className="capitalize">{p.purpose}</span><b>{p.calls}</b></div>)}
      </CardContent></Card>
    </div>
  );
}

function BillingTab() {
  const { data, loading } = useApi<any>("/api/billing/admin/invoices");
  if (loading || !data) return <Skeleton className="h-60" />;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2 text-sm"><Badge tone="success">Real revenue: ₹{data.revenue.toLocaleString("en-IN")}</Badge><Badge tone="warning">Outstanding: ₹{data.outstanding.toLocaleString("en-IN")}</Badge><Badge>Test payments: {data.test_payments}</Badge></div>
      <Table head={["Invoice", "Customer", "Job", "Tier", "Amount", "Status", "Created"]} rows={data.invoices.map((i: any) => [
        <span className="font-mono text-xs">{i.number}</span>, i.owner_email, <Link className="font-mono text-xs text-primary" to={`/app/jobs/${i.job_id}`}>{i.job_id}</Link>,
        i.tier, `₹${i.amount_due.toLocaleString("en-IN")}`, <Badge tone={i.status === "paid" ? "success" : "warning"}>{i.status}{i.status === "paid" && i.payment_mode === "test" ? " (test)" : ""}</Badge>, formatDate(i.created_at)])} />
    </div>
  );
}

function SubsTab() {
  const { data, loading, reload } = useApi<any[]>("/api/billing/admin/subscriptions", { poll: 10000 });
  const plans = useApi<any>("/api/billing/plans");
  const [ver, setVer] = useState(0);
  const decide = async (id: number, d: "approve" | "reject") => {
    const note = d === "reject" ? (window.prompt("Reason shown to the customer (optional):") ?? "") : "";
    try { await api.post(`/api/billing/admin/subscriptions/${id}/${d}`, { note }); toast.success(d === "approve" ? "Subscription activated" : "Payment rejected"); void reload(); }
    catch (e) { toast.error(errorMessage(e)); }
  };
  const upload = async (f: File) => {
    const fd = new FormData(); fd.append("file", f);
    try { await api.post("/api/billing/admin/payment-qr", fd); toast.success("Payment QR code updated"); setVer((v) => v + 1); void plans.reload(); }
    catch (e) { toast.error(errorMessage(e)); }
  };
  return (
    <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
      <Card><CardHeader><CardTitle>Payment QR code</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
        {plans.data?.upi.qr_available ? <img key={ver} src={`/api/billing/qr?v=${ver}`} alt="UPI QR" className="mx-auto h-52 w-52 rounded-lg bg-white object-contain p-2" /> : <p className="text-muted-foreground">No QR uploaded yet.</p>}
        <label className="block cursor-pointer rounded-lg border border-dashed p-3 text-center text-xs text-muted-foreground hover:bg-muted/40">Upload UPI QR (PNG/JPG/WEBP)
          <input type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} /></label>
        <p className="text-xs text-muted-foreground">UPI ID shown to customers: {plans.data?.upi.upi_id || "not set (UPI_ID in .env)"}</p>
      </CardContent></Card>
      {loading ? <Skeleton className="h-60" /> : <Table head={["Customer", "Plan", "Amount", "Method / reference", "Status", "Submitted", ""]} rows={(data ?? []).map((s) => [
        <span className="text-xs">{s.owner_email}</span>, <span>{s.plan_name}<div className="text-xs text-muted-foreground">{s.services} svc · {s.months} mo</div></span>,
        `\u20b9${s.amount.toLocaleString("en-IN")}`, <span className="font-mono text-xs">{s.method}<br />{s.reference}</span>,
        <Badge tone={s.status === "active" ? "success" : s.status === "pending_verification" ? "warning" : "neutral"}>{s.status}</Badge>, timeAgo(s.created_at),
        s.status === "pending_verification" ? <div className="flex gap-1"><Button size="sm" variant="success" onClick={() => decide(s.id, "approve")}>Approve</Button><Button size="sm" variant="outline" onClick={() => decide(s.id, "reject")}>Reject</Button></div> : null,
      ])} />}
    </div>
  );
}
