import { t as tx } from "@/lib/i18n";
import { motion } from "framer-motion";
import { Activity, Bug, FileCode2, FolderTree, Github, HeartPulse, Loader2, Moon, Package, Play, Plus, ShieldAlert,
  Trash2, UploadCloud } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { AnimatedNumber, CodeBlock, PageHeader } from "@/components/common";
import { DataRetentionCard, type RetentionInfo } from "@/components/DataRetention";
import { BugScanCard } from "@/components/BugScan";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Dialog, EmptyState, ErrorState, Progress,
  Select, SeverityBadge, Skeleton, StatusBadge, Switch } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Issue, JobSummary, Project, ScanSummary } from "@/lib/types";
import { formatDate, formatDuration, timeAgo } from "@/lib/utils";

interface Detail extends Project {
  jobs: JobSummary[]; issues: Issue[]; files: { path: string; size: number }[]; dependencies: string[];
  health: { score: number; open_items: number; security: ScanSummary | null };
  stats: { total_jobs: number; verified: number; failed: number };
  retention: RetentionInfo;
}

export default function ProjectDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const { data: p, error, loading, reload } = useApi<Detail>(`/api/projects/${id}`, { poll: (d) => (d?.jobs.some((j) => ["SUBMITTED", "ANALYZING", "TWIN_CREATED", "REPRODUCING", "FIX_GENERATED", "TESTING"].includes(j.status)) ? 3000 : false) });
  const [scanning, setScanning] = useState(false);
  const [patching, setPatching] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [viewFile, setViewFile] = useState<{ path: string; content: string } | null>(null);

  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (loading || !p) return <div className="space-y-4"><Skeleton className="h-12 w-80" /><div className="grid gap-4 lg:grid-cols-3"><Skeleton className="h-48" /><Skeleton className="h-48" /><Skeleton className="h-48" /></div></div>;

  const scan = async () => {
    setScanning(true);
    try {
      const r = await api.post<ScanSummary>(`/api/security/projects/${p.id}/scan`);
      toast.success(`Security scan complete: ${r.data.counts.total} findings`, { description: `Risk level: ${r.data.risk_level}` });
      void reload();
    } catch (e) { toast.error(errorMessage(e)); } finally { setScanning(false); }
  };
  const patch = async () => {
    setPatching(true);
    try {
      const r = await api.post<JobSummary>(`/api/security/projects/${p.id}/patch`);
      toast.success("Security patch check started");
      nav(`/app/jobs/${r.data.id}`);
    } catch (e) { toast.error(errorMessage(e)); } finally { setPatching(false); }
  };
  const del = async () => {
    try {
      await api.delete(`/api/projects/${p.id}`);
      toast.success("Project deleted");
      nav("/app/projects");
    } catch (e) { toast.error(errorMessage(e)); }
  };
  const toggleNightly = async (enabled: boolean, hour = p.nightly_patch_hour) => {
    try {
      await api.patch(`/api/projects/${p.id}/nightly`, { enabled, hour });
      toast.success(enabled ? `Nightly security checks enabled (${hour}:00 UTC)` : "Nightly checks disabled");
      void reload();
    } catch (e) { toast.error(errorMessage(e)); }
  };
  const open = async (path: string) => {
    try {
      const r = await api.get(`/api/projects/${p.id}/file`, { params: { path } });
      setViewFile(r.data);
    } catch (e) { toast.error(errorMessage(e)); }
  };
  const sec = p.health.security;
  const healthTone = p.health.score >= 80 ? "success" : p.health.score >= 50 ? "primary" : "danger";

  return (
    <div>
      <PageHeader eyebrow={p.is_demo ? "Demo project" : "Project"} title={p.name} description={p.description}
        actions={<>
          <Button variant="outline" onClick={scan} loading={scanning} disabled={!p.has_source}><ShieldAlert className="h-4 w-4" />{tx("Security scan")}</Button>
          <Button variant="outline" onClick={patch} loading={patching} disabled={!p.has_source}><Package className="h-4 w-4" />{tx("Run patch check")}</Button>
          <Link to={`/app/issues/new?project=${p.id}`}><Button disabled={!p.has_source}><Plus className="h-4 w-4" />{tx("Report issue")}</Button></Link>
        </>} />

      <div className="mb-4"><BugScanCard projectId={p.id} hasSource={!!p.has_source} /></div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><HeartPulse className="h-4 w-4 text-electric-400" />{tx("Project health")}</CardTitle><CardDescription>{tx("Based on repair outcomes and the latest scan")}</CardDescription></CardHeader>
          <CardContent>
            <div className="flex items-end gap-2"><span className="font-display text-5xl font-bold"><AnimatedNumber value={p.health.score} /></span><span className="mb-2 text-muted-foreground">/ 100</span></div>
            <Progress value={p.health.score} tone={healthTone} className="mt-3" />
            <div className="mt-4 grid grid-cols-3 gap-2 text-center text-xs">
              <div className="rounded-lg bg-muted/40 p-2"><p className="font-display text-lg font-bold">{p.stats.total_jobs}</p><p className="text-muted-foreground">{tx("jobs")}</p></div>
              <div className="rounded-lg bg-emerald-500/10 p-2"><p className="font-display text-lg font-bold text-emerald-500">{p.stats.verified}</p><p className="text-muted-foreground">{tx("verified")}</p></div>
              <div className="rounded-lg bg-rose-500/10 p-2"><p className="font-display text-lg font-bold text-rose-500">{p.stats.failed}</p><p className="text-muted-foreground">{tx("failed")}</p></div>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><ShieldAlert className="h-4 w-4 text-violet-400" />{tx("Security status")}</CardTitle><CardDescription>{sec ? `Last scan ${timeAgo(sec.created_at)}` : "Not scanned yet"}</CardDescription></CardHeader>
          <CardContent>
            {sec ? (
              <>
                <Badge tone={sec.risk_level === "critical" || sec.risk_level === "high" ? "danger" : sec.risk_level === "medium" ? "warning" : "success"} className="capitalize">{tx("Risk: ")}{sec.risk_level}</Badge>
                <div className="mt-3 grid grid-cols-4 gap-2 text-center text-xs">
                  {["critical", "high", "medium", "low"].map((s) => <div key={s} className="rounded-lg bg-muted/40 p-2"><p className="font-display text-lg font-bold">{sec.counts[s] ?? 0}</p><p className="capitalize text-muted-foreground">{s}</p></div>)}
                </div>
                <Link to="/app/security" className="mt-3 inline-block text-xs text-primary hover:underline">{tx("View findings →")}</Link>
              </>
            ) : <Button size="sm" variant="outline" onClick={scan} loading={scanning} disabled={!p.has_source}>{tx("Run first scan")}</Button>}
            <div className="mt-4 flex items-center justify-between rounded-lg border p-3">
              <div className="text-sm"><p className="flex items-center gap-1.5 font-medium"><Moon className="h-3.5 w-3.5" />{tx("Nightly patch service")}</p><p className="text-xs text-muted-foreground">{tx("Scan, upgrade in a twin, test, ask approval")}</p></div>
              <Switch checked={p.nightly_patch_enabled} onChange={(v) => toggleNightly(v)} />
            </div>
            {p.nightly_patch_enabled && (
              <div className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">{tx("Run at")}
                <Select className="h-8 w-24" value={p.nightly_patch_hour} onChange={(e) => toggleNightly(true, +e.target.value)}>
                  {Array.from({ length: 24 }).map((_, h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>)}
                </Select>{tx("UTC")}
              </div>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2">{p.source_type === "github" ? <Github className="h-4 w-4" /> : <FileCode2 className="h-4 w-4" />}{tx("Repository")}</CardTitle><CardDescription>{tx("Source and dependencies")}</CardDescription></CardHeader>
          <CardContent className="space-y-2 text-sm">
            <Row k="Source" v={p.data_deleted_at ? "deleted" : p.has_source ? p.source_type + (p.encrypted_at_rest ? " (encrypted)" : "") : "none uploaded"} />
            {p.github_repo && <Row k="GitHub" v={`${p.github_repo} @ ${p.github_branch}`} />}
            <Row k="Framework" v={p.framework} />
            <Row k="Files / lines" v={`${p.file_count} / ${p.total_lines.toLocaleString()}`} />
            <Row k="Created" v={formatDate(p.created_at)} />
            {!p.has_source && !p.data_deleted_at && <UploadInline projectId={p.id} onDone={reload} />}
            {p.dependencies.length > 0 && <div className="flex flex-wrap gap-1 pt-2">{p.dependencies.map((d) => <span key={d} className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px]">{d}</span>)}</div>}
          </CardContent>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle className="flex items-center gap-2"><Activity className="h-4 w-4" />{tx("Repair history")}</CardTitle></CardHeader>
          <CardContent>
            {p.jobs.length === 0 ? <EmptyState icon={Bug} title="No repairs yet" description={p.is_demo ? "Report one of the three seeded ShopKart bugs." : "Report an issue to start a repair."}
              action={<Link to={`/app/issues/new?project=${p.id}`}><Button size="sm">{tx("Report issue")}</Button></Link>} /> : (
              <div className="space-y-2">
                {p.jobs.map((j, i) => (
                  <motion.div key={j.id} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.03 }}>
                    <Link to={`/app/jobs/${j.id}`} className="flex flex-col gap-2 rounded-lg border p-3 transition-colors hover:border-electric-500/40 hover:bg-muted/30 md:flex-row md:items-center">
                      <span className="font-mono text-xs text-muted-foreground">{j.id}</span>
                      <span className="flex-1 truncate text-sm">{j.title}</span>
                      {j.job_type === "security_patch" ? <Badge tone="violet">{tx("patch")}</Badge> : <SeverityBadge severity={j.severity} />}
                      <span className="w-14 text-xs text-muted-foreground">{formatDuration(j.duration_seconds)}</span>
                      <StatusBadge status={j.status} />
                    </Link>
                  </motion.div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><FolderTree className="h-4 w-4" />{tx("Files")}</CardTitle><CardDescription>{tx("Read-only view")}</CardDescription></CardHeader>
          <CardContent>
            <div className="scrollbar-thin max-h-80 space-y-0.5 overflow-auto font-mono text-xs">
              {p.files.map((f) => <button key={f.path} onClick={() => open(f.path)} className="block w-full truncate rounded px-2 py-1 text-left hover:bg-muted">{f.path}</button>)}
              {p.files.length === 0 && <p className="text-muted-foreground">{tx("No files.")}</p>}
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="mt-4">
        <DataRetentionCard projectId={p.id} retention={p.retention} encrypted={p.encrypted_at_rest} deletedAt={p.data_deleted_at}
          isDemo={p.is_demo} onChange={reload} />
      </div>

      <div className="mt-6 flex justify-end"><Button variant="ghost" className="text-rose-500" onClick={() => setConfirm(true)}><Trash2 className="h-4 w-4" />{tx("Delete project")}</Button></div>
      <Dialog open={confirm} onClose={() => setConfirm(false)} title="Delete this project?" description={tx("Its source code, issues, repair jobs and reports will be permanently removed, and you will receive a signed deletion certificate by email.")}>
        <div className="flex justify-end gap-2"><Button variant="ghost" onClick={() => setConfirm(false)}>{tx("Cancel")}</Button><Button variant="danger" onClick={del}>{tx("Delete permanently")}</Button></div>
      </Dialog>
      <Dialog open={!!viewFile} onClose={() => setViewFile(null)} title={viewFile?.path ?? ""} className="max-w-3xl">
        {viewFile && <CodeBlock code={viewFile.content} title={viewFile.path} maxHeight={500} />}
      </Dialog>
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return <div className="flex justify-between gap-3"><span className="text-muted-foreground">{k}</span><span className="truncate text-right font-medium capitalize">{v}</span></div>;
}

function UploadInline({ projectId, onDone }: { projectId: number; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  return (
    <label className="mt-2 flex cursor-pointer items-center justify-center gap-2 rounded-lg border border-dashed p-3 text-xs text-muted-foreground hover:bg-muted/40">
      {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <UploadCloud className="h-4 w-4" />}{tx("Upload source ZIP")}
      <input type="file" accept=".zip" className="hidden" onChange={async (e) => {
        const f = e.target.files?.[0];
        if (!f) return;
        setBusy(true);
        const fd = new FormData();
        fd.append("file", f);
        try { await api.post(`/api/projects/${projectId}/upload`, fd); toast.success("Source uploaded"); onDone(); }
        catch (err) { toast.error(errorMessage(err)); } finally { setBusy(false); }
      }} />
    </label>
  );
}
