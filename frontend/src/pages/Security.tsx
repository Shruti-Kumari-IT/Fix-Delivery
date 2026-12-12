import { t as tx } from "@/lib/i18n";
import { motion } from "framer-motion";
import { AlertTriangle, ArrowUpCircle, Moon, Package, ShieldAlert, ShieldCheck, Wrench } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { AnimatedNumber, PageHeader } from "@/components/common";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Dialog, EmptyState, ErrorState, SeverityBadge, Skeleton, StatusBadge } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { JobSummary, Project, ScanSummary } from "@/lib/types";
import { timeAgo } from "@/lib/utils";

interface PatchDash {
  projects: { project: Project; latest_scan: ScanSummary | null; patch_jobs: JobSummary[] }[];
  totals: Record<string, number>; nightly_enabled: number;
}

export default function Security() {
  const { data, error, loading, reload } = useApi<PatchDash>("/api/security/patch-dashboard", { poll: 8000 });
  const [scan, setScan] = useState<ScanSummary | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const nav = useNavigate();
  const openScan = async (id: number) => {
    try { setScan((await api.get<ScanSummary>(`/api/security/scans/${id}`)).data); } catch (e) { toast.error(errorMessage(e)); }
  };
  const run = async (key: string, fn: () => Promise<any>) => {
    setBusy(key);
    try { await fn(); } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(null); void reload(); }
  };
  if (error) return <ErrorState message={error} onRetry={reload} />;
  return (
    <div>
      <PageHeader eyebrow="Security" title="Security scans & nightly patches"
        description="Static scans (secrets, dangerous code, insecure config, vulnerable dependencies, end-of-life runtimes) and twin-tested dependency upgrades. Production dependencies are never upgraded automatically." />
      {loading || !data ? <Skeleton className="h-64" /> : (
        <>
          <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {(["critical", "high", "medium", "low"] as const).map((s, i) => (
              <motion.div key={s} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.06 }}>
                <Card className="p-5"><p className="text-xs uppercase tracking-wider text-muted-foreground">{s}{tx(" findings")}</p>
                  <p className={`mt-2 font-display text-3xl font-bold ${s === "critical" ? "text-rose-500" : s === "high" ? "text-amber-500" : ""}`}><AnimatedNumber value={data.totals[s] ?? 0} /></p></Card>
              </motion.div>
            ))}
            <Card className="p-5"><p className="text-xs uppercase tracking-wider text-muted-foreground">{tx("Nightly service")}</p><p className="mt-2 font-display text-3xl font-bold"><AnimatedNumber value={data.nightly_enabled} /></p><p className="text-xs text-muted-foreground">{tx("projects enabled")}</p></Card>
          </div>
          {data.projects.length === 0 && <EmptyState icon={ShieldCheck} title="No projects" description="Add a project to scan it." action={<Link to="/app/projects"><Button>{tx("Projects")}</Button></Link>} />}
          <div className="space-y-4">
            {data.projects.map(({ project: p, latest_scan: s, patch_jobs }) => (
              <Card key={p.id}>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div><CardTitle>{p.name}</CardTitle><CardDescription>{s ? `Last scan ${timeAgo(s.created_at)} · ${s.tools_run.length} tools` : "Never scanned"}{p.nightly_patch_enabled ? ` · nightly at ${String(p.nightly_patch_hour).padStart(2, "0")}:00 UTC` : ""}</CardDescription></div>
                    <div className="flex flex-wrap gap-2">
                      {p.nightly_patch_enabled && <Badge tone="violet"><Moon className="h-3 w-3" />{tx("Nightly on")}</Badge>}
                      <Button size="sm" variant="outline" disabled={!p.has_source} loading={busy === `s${p.id}`} onClick={() => run(`s${p.id}`, async () => { const r = await api.post(`/api/security/projects/${p.id}/scan`); toast.success(`${r.data.counts.total} findings`); })}><ShieldAlert className="h-4 w-4" />{tx("Scan now")}</Button>
                      <Button size="sm" disabled={!p.has_source} loading={busy === `p${p.id}`} onClick={() => run(`p${p.id}`, async () => { const r = await api.post(`/api/security/projects/${p.id}/patch`); nav(`/app/jobs/${r.data.id}`); })}><Package className="h-4 w-4" />{tx("Run patch check")}</Button>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="grid gap-4 lg:grid-cols-2">
                  <div>
                    {s ? (
                      <>
                        <div className="flex flex-wrap gap-2">
                          <Badge tone={["critical", "high"].includes(s.risk_level) ? "danger" : s.risk_level === "medium" ? "warning" : "success"} className="capitalize">{tx("Risk ")}{s.risk_level}</Badge>
                          {Object.entries(s.counts).filter(([k, v]) => k !== "total" && v).map(([k, v]) => <Badge key={k} className="capitalize">{k}: {v}</Badge>)}
                        </div>
                        {s.recommended_upgrades.length > 0 && (
                          <div className="mt-3 space-y-1.5">
                            <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">{tx("Recommended upgrades")}</p>
                            {s.recommended_upgrades.map((u) => (
                              <div key={u.package} className="flex flex-wrap items-center gap-2 rounded-md border p-2 text-xs">
                                <ArrowUpCircle className="h-3.5 w-3.5 text-electric-400" /><code className="font-mono font-semibold">{u.package}</code>
                                <span className="text-muted-foreground">{u.current} → <b className="text-foreground">{u.target}</b></span><SeverityBadge severity={u.severity} />
                                <span className="text-muted-foreground">{u.advisories.join(", ")}</span>
                              </div>
                            ))}
                          </div>
                        )}
                        <Button size="sm" variant="link" className="mt-2" onClick={() => openScan(s.id)}>{tx("View all findings →")}</Button>
                      </>
                    ) : <p className="text-sm text-muted-foreground">{tx("Run a scan to see findings.")}</p>}
                  </div>
                  <div>
                    <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">{tx("Patch deliveries")}</p>
                    {patch_jobs.length === 0 ? <p className="text-sm text-muted-foreground">{tx("No patch checks yet.")}</p> : patch_jobs.map((j) => (
                      <Link key={j.id} to={`/app/jobs/${j.id}`} className="mb-1.5 flex items-center gap-2 rounded-md border p-2 text-xs hover:bg-muted/40">
                        <Wrench className="h-3.5 w-3.5" /><span className="font-mono">{j.id}</span><span className="text-muted-foreground">{timeAgo(j.created_at)}</span><span className="ml-auto"><StatusBadge status={j.status} /></span>
                      </Link>
                    ))}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </>
      )}
      <Dialog open={!!scan} onClose={() => setScan(null)} title={`Security report · ${scan?.project_name ?? ""}`} description={scan ? `Scan #${scan.id} · ${scan.counts.total} findings` : ""} className="max-w-4xl">
        {scan && (
          <div className="space-y-3">
            <div className="flex flex-wrap gap-1.5 text-xs">{scan.tools_run.map((t) => <Badge key={t} tone="success">{t}</Badge>)}{scan.tools_unavailable.map((t) => <Badge key={t.tool} tone="neutral">{t.tool}{tx(": unavailable")}</Badge>)}</div>
            {scan.tools_unavailable.length > 0 && <p className="text-xs text-muted-foreground"><AlertTriangle className="mr-1 inline h-3 w-3" />{scan.tools_unavailable.map((t) => `${t.tool} ${t.reason}`).join("; ")}</p>}
            <div className="scrollbar-thin max-h-[55vh] space-y-2 overflow-auto pr-1">
              {scan.findings?.map((f, i) => (
                <div key={i} className="rounded-lg border p-3 text-sm">
                  <div className="flex flex-wrap items-center gap-2"><SeverityBadge severity={f.severity} /><span className="font-medium">{f.title}</span><span className="ml-auto font-mono text-xs text-muted-foreground">{f.file}{f.line ? `:${f.line}` : ""}</span></div>
                  {f.detail && <code className="mt-1 block truncate font-mono text-xs text-muted-foreground">{f.detail}</code>}
                  <p className="mt-1 text-xs"><span className="text-muted-foreground">{f.tool} · </span>{f.recommendation}</p>
                </div>
              ))}
            </div>
          </div>
        )}
      </Dialog>
    </div>
  );
}
