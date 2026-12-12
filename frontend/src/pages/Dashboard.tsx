import { t as tx } from "@/lib/i18n";
import { motion } from "framer-motion";
import { Activity, AlertOctagon, CheckCircle2, ClipboardCheck, FolderGit2, Gauge, Hourglass, Plus, Search, Timer } from "lucide-react";
import { Link } from "react-router-dom";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { fadeUp, PageHeader, StatCard, stagger } from "@/components/common";
import { Core3D } from "@/three";
import { Button, Card, CardContent, CardDescription, CardHeader, CardTitle, EmptyState, ErrorState, Skeleton, StatusBadge } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { STATUS_META } from "@/lib/status";
import type { JobStatus, JobSummary } from "@/lib/types";
import { cn, formatDuration, timeAgo } from "@/lib/utils";

interface Stats {
  total_projects: number; total_issues: number; investigating: number; fixed: number; failed: number; pending_approvals: number;
  avg_repair_seconds: number | null; success_rate: number | null;
  status_distribution: { status: JobStatus; count: number }[];
  timeline: { label: string; submitted: number; fixed: number; failed: number; avg_duration: number }[];
  outcomes: { name: string; value: number }[];
  recent_activity: { job_id: string; status: string; level: string; message: string; created_at: string }[];
  recent_jobs: JobSummary[];
}

const TONE_COLORS: Record<string, string> = { neutral: "#64748b", info: "#38bdf8", processing: "#2f6bff", success: "#10b981", warning: "#f59e0b", danger: "#f43f5e", violet: "#8b5cf6" };

const tooltipStyle = { contentStyle: { background: "hsl(var(--card))", border: "1px solid hsl(var(--border))", borderRadius: 10, fontSize: 12 }, labelStyle: { color: "hsl(var(--muted-foreground))" } };

export default function Dashboard() {
  const { user } = useAuth();
  const { data, error, loading, reload } = useApi<Stats>("/api/dashboard", { poll: 6000 });
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (loading || !data) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-10 w-72" />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-28" />)}</div>
        <div className="grid gap-4 lg:grid-cols-3"><Skeleton className="h-72 lg:col-span-2" /><Skeleton className="h-72" /></div>
      </div>
    );
  }
  const empty = data.total_issues === 0 && data.recent_jobs.length === 0;
  return (
    <div>
      <PageHeader eyebrow="Overview" title={`Hello${user?.full_name ? ", " + user.full_name.split(" ")[0] : ""}`}
        description="Live status of your repair deliveries, computed from your projects and jobs."
        actions={<><Link to="/app/projects"><Button variant="outline"><FolderGit2 className="h-4 w-4" />{tx("Projects")}</Button></Link><Link to="/app/issues/new"><Button><Plus className="h-4 w-4" />{tx("Report issue")}</Button></Link></>} />

      <motion.div initial={{ opacity: 0, y: 16, rotateX: 18 }} animate={{ opacity: 1, y: 0, rotateX: 0 }} transition={{ duration: 0.7 }} style={{ transformPerspective: 1200 }}
        className="depth-shadow relative mb-6 overflow-hidden rounded-2xl border bg-gradient-to-br from-navy-900 via-navy-800 to-violet-950/70 text-white">
        <div className="grid-bg absolute inset-0 opacity-10" />
        <div className="relative grid items-center gap-2 md:grid-cols-[1.2fr_1fr]">
          <div className="p-6 md:p-8">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-electric-300">{tx("Repair engine online")}</p>
            <h2 className="text-3d mt-2 font-display text-2xl font-bold md:text-3xl">{tx("Every fix proven in an Error Twin before it reaches you.")}</h2>
            <div className="mt-5 flex flex-wrap gap-3 text-sm">
              {[["Active twins", data.investigating], ["Verified fixes", data.fixed], ["Awaiting you", data.pending_approvals]].map(([k, v]) => (
                <div key={String(k)} className="rounded-xl border border-white/10 bg-white/5 px-4 py-2 backdrop-blur"><p className="text-[11px] text-slate-400">{k}</p><p className="font-display text-xl font-bold">{v}</p></div>
              ))}
            </div>
          </div>
          <div className="h-56 md:h-64"><Core3D /></div>
        </div>
      </motion.div>

      <motion.div variants={stagger} initial="hidden" animate="show" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Projects" value={data.total_projects} icon={FolderGit2} />
        <StatCard label="Reported issues" value={data.total_issues} icon={Search} tone="violet" />
        <StatCard label="Being investigated" value={data.investigating} icon={Activity} tone="amber" />
        <StatCard label="Verified fixes" value={data.fixed} icon={CheckCircle2} tone="emerald" />
        <StatCard label="Failed / needs review" value={data.failed} icon={AlertOctagon} tone="rose" />
        <StatCard label="Avg. repair time" value={data.avg_repair_seconds} icon={Timer} decimals={1} suffix="s" hint={data.avg_repair_seconds === null ? "no verified fixes yet" : "submit → verified"} />
        <StatCard label="Success rate" value={data.success_rate} icon={Gauge} decimals={0} suffix="%" tone="emerald" hint={data.success_rate === null ? "no finished repairs yet" : undefined} />
        <StatCard label="Pending approvals" value={data.pending_approvals} icon={ClipboardCheck} tone="violet" />
      </motion.div>

      {empty ? (
        <div className="mt-8">
          <EmptyState icon={Hourglass} title="No repairs yet" description="Load the ShopKart demo project and report one of its seeded bugs to watch a complete verified repair."
            action={<Link to="/app/projects"><Button>{tx("Set up the demo project")}</Button></Link>} />
        </div>
      ) : (
        <>
          <div className="mt-6 grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader><CardTitle>{tx("Issues over time")}</CardTitle><CardDescription>{tx("Submitted, verified and unsuccessful repairs (last 14 days)")}</CardDescription></CardHeader>
              <CardContent className="h-72">
                <ResponsiveContainer>
                  <AreaChart data={data.timeline}>
                    <defs>
                      {[["s", "#2f6bff"], ["f", "#10b981"], ["x", "#f43f5e"]].map(([id, c]) => (
                        <linearGradient key={id} id={`g${id}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={c} stopOpacity={0.35} /><stop offset="100%" stopColor={c} stopOpacity={0} /></linearGradient>
                      ))}
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} axisLine={false} tickLine={false} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} axisLine={false} tickLine={false} width={28} />
                    <Tooltip {...tooltipStyle} />
                    <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
                    <Area type="monotone" dataKey="submitted" name="Submitted" stroke="#2f6bff" fill="url(#gs)" strokeWidth={2} animationDuration={1200} />
                    <Area type="monotone" dataKey="fixed" name="Verified" stroke="#10b981" fill="url(#gf)" strokeWidth={2} animationDuration={1400} />
                    <Area type="monotone" dataKey="failed" name="Unsuccessful" stroke="#f43f5e" fill="url(#gx)" strokeWidth={2} animationDuration={1600} />
                  </AreaChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>{tx("Repair status distribution")}</CardTitle><CardDescription>{tx("All jobs by current status")}</CardDescription></CardHeader>
              <CardContent className="h-72">
                <ResponsiveContainer>
                  <PieChart>
                    <Pie data={data.status_distribution} dataKey="count" nameKey="status" innerRadius={55} outerRadius={85} paddingAngle={3} animationDuration={1200}>
                      {data.status_distribution.map((d) => <Cell key={d.status} fill={TONE_COLORS[STATUS_META[d.status]?.tone ?? "neutral"]} stroke="none" />)}
                    </Pie>
                    <Tooltip {...tooltipStyle} formatter={(v: number, n: string) => [v, STATUS_META[n as JobStatus]?.label ?? n]} />
                    <Legend iconType="circle" wrapperStyle={{ fontSize: 11 }} formatter={(v: string) => STATUS_META[v as JobStatus]?.label ?? v} />
                  </PieChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-3">
            <Card>
              <CardHeader><CardTitle>{tx("Successful vs unsuccessful")}</CardTitle><CardDescription>{tx("Repair outcomes (rejected fixes excluded)")}</CardDescription></CardHeader>
              <CardContent className="h-60">
                <ResponsiveContainer>
                  <BarChart data={data.outcomes} layout="vertical" margin={{ left: 10 }}>
                    <XAxis type="number" allowDecimals={false} hide />
                    <YAxis type="category" dataKey="name" width={110} tick={{ fontSize: 12, fill: "hsl(var(--muted-foreground))" }} axisLine={false} tickLine={false} />
                    <Tooltip {...tooltipStyle} cursor={{ fill: "hsl(var(--muted) / .4)" }} />
                    <Bar dataKey="value" radius={[0, 8, 8, 0]} animationDuration={1200}>
                      <Cell fill="#10b981" /><Cell fill="#f43f5e" />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>{tx("Average repair duration")}</CardTitle><CardDescription>{tx("Seconds from submission to verified fix, per day")}</CardDescription></CardHeader>
              <CardContent className="h-60">
                <ResponsiveContainer>
                  <BarChart data={data.timeline}>
                    <defs><linearGradient id="gd" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#8b5cf6" /><stop offset="100%" stopColor="#2f6bff" /></linearGradient></defs>
                    <XAxis dataKey="label" tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }} axisLine={false} tickLine={false} interval={2} />
                    <YAxis tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }} axisLine={false} tickLine={false} width={30} />
                    <Tooltip {...tooltipStyle} cursor={{ fill: "hsl(var(--muted) / .4)" }} />
                    <Bar dataKey="avg_duration" name="Avg seconds" fill="url(#gd)" radius={[6, 6, 0, 0]} animationDuration={1200} />
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle>{tx("Recent activity")}</CardTitle><CardDescription>{tx("Live events from your repair jobs")}</CardDescription></CardHeader>
              <CardContent>
                <div className="scrollbar-thin max-h-60 space-y-3 overflow-auto pr-1">
                  {data.recent_activity.map((a, i) => (
                    <motion.div key={i} variants={fadeUp} initial="hidden" animate="show" transition={{ delay: i * 0.03 }} className="flex gap-3">
                      <span className={cn("mt-1.5 h-2 w-2 shrink-0 rounded-full", { success: "bg-emerald-400", warning: "bg-amber-400", error: "bg-rose-400", info: "bg-electric-400" }[a.level] ?? "bg-electric-400")} />
                      <div className="min-w-0">
                        <Link to={`/app/jobs/${a.job_id}`} className="line-clamp-2 text-xs hover:text-primary">{a.message}</Link>
                        <p className="text-[10px] text-muted-foreground">{a.job_id} · {timeAgo(a.created_at)}</p>
                      </div>
                    </motion.div>
                  ))}
                </div>
              </CardContent>
            </Card>
          </div>

          <Card className="mt-4">
            <CardHeader className="flex-row items-center justify-between"><div><CardTitle>{tx("Recent repair jobs")}</CardTitle></div><Link to="/app/jobs" className="text-sm text-primary hover:underline">{tx("View all")}</Link></CardHeader>
            <CardContent className="space-y-2">
              {data.recent_jobs.map((j) => (
                <Link key={j.id} to={`/app/jobs/${j.id}`} className="flex flex-col gap-2 rounded-lg border p-3 transition-colors hover:border-electric-500/40 hover:bg-muted/30 md:flex-row md:items-center">
                  <span className="font-mono text-xs text-muted-foreground">{j.id}</span>
                  <span className="flex-1 truncate text-sm font-medium">{j.title}</span>
                  <span className="text-xs text-muted-foreground">{j.project_name}</span>
                  <span className="text-xs text-muted-foreground">{formatDuration(j.duration_seconds)}</span>
                  <StatusBadge status={j.status} />
                </Link>
              ))}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
