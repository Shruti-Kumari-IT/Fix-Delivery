import { t as tx } from "@/lib/i18n";
import { motion } from "framer-motion";
import { ClipboardCheck, Download, FastForward, FileArchive, FileJson, GitPullRequest, PackageCheck, RefreshCw, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { PageHeader } from "@/components/common";
import { DeliveryPromise, PaymentCard } from "@/components/PaymentCard";
import ReviewCard from "@/components/ReviewCard";
import { AnalysisCard, BugRegionCard, ChangesPanel, InjectionCard, IssueCard, QualityCard, RepairSearchCard, ReportCard, TestsPanel, Timeline, TwinCard } from "@/components/jobPanels";
import { Badge, Button, Card, CardContent, ErrorState, Progress, Skeleton, StatusBadge, Tabs } from "@/components/ui";
import { StageVisual, usePacedStatus, WorkflowTracker } from "@/components/workflow";
import { api, download, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { isActive } from "@/lib/status";
import type { JobDetail as Job } from "@/lib/types";
import { formatDate, formatDuration } from "@/lib/utils";

type Tab = "overview" | "changes" | "tests" | "report" | "timeline";

export default function JobDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const { data: job, error, loading, reload, setData } = useApi<Job>(`/api/jobs/${id}`, { poll: (d) => (!d || isActive(d.status) ? 1200 : false) });
  const paced = usePacedStatus(job);
  const [tab, setTab] = useState<Tab>("overview");
  const [busy, setBusy] = useState<string | null>(null);

  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (loading || !job || !paced.status) return <div className="space-y-4"><Skeleton className="h-12 w-96" /><Skeleton className="h-28" /><Skeleton className="h-80" /></div>;

  const act = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try { await fn(); toast.success(ok); await reload(); } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(null); }
  };
  const shownStatus = paced.status;
  const paid = job.invoice?.status === "paid" || job.invoice?.status === "waived";

  const settled = paced.caughtUp;

  return (
    <div>
      <PageHeader eyebrow={job.job_type === "security_patch" ? "Security patch job" : "Repair job"} title={job.title}
        description={`${job.id} · ${job.project_name} · submitted ${formatDate(job.created_at)}`}
        actions={<>
          {!settled && <Button variant="ghost" size="sm" onClick={paced.skip}><FastForward className="h-4 w-4" />{tx("Skip animation")}</Button>}
          {job.status === "WAITING_FOR_APPROVAL" && settled && <Link to={`/app/jobs/${job.id}/review`}><Button><ClipboardCheck className="h-4 w-4" />{tx("Review & approve")}</Button></Link>}
          {(job.status === "FAILED" || job.status === "NEEDS_INVESTIGATION") && (
            <Button variant="outline" loading={busy === "retry"} onClick={() => act("retry", async () => { const r = await api.post(`/api/jobs/${job.id}/retry`); nav(`/app/jobs/${r.data.id}`); }, "Retry submitted")}><RotateCcw className="h-4 w-4" />{tx("Retry")}</Button>
          )}
        </>} />

      <Card className="mb-4 overflow-hidden">
        <CardContent className="pt-5">
          <div className="mb-4 flex flex-wrap items-center gap-3">
            {shownStatus === "COMPLETED" && !job.events.some((e) => e.status === "VERIFIED")
              ? <Badge tone="success">{tx(job.job_type === "security_patch" ? "Check complete · no upgrades needed" : "Completed · no code changes")}</Badge>
              : <StatusBadge status={shownStatus} />}
            {job.job_type === "security_patch" && <Badge tone="violet">{tx("Deterministic upgrade engine")}</Badge>}
            {job.runner && <Badge tone="info">{tx("Twin runner: ")}{job.runner}</Badge>}
            <span className="ml-auto text-xs text-muted-foreground">{job.duration_seconds ? `Total ${formatDuration(job.duration_seconds)}` : isActive(job.status) ? "Running…" : ""}</span>
          </div>
          <Progress value={settled ? job.progress : Math.min(job.progress, 15 + paced.reached.length * 10)} tone={job.status === "FAILED" ? "danger" : shownStatus === "COMPLETED" || shownStatus === "WAITING_FOR_APPROVAL" ? "success" : "primary"} />
          <div className="mt-6"><WorkflowTracker status={shownStatus} reached={paced.reached} /></div>
          <div className="mt-4"><DeliveryPromise job={job} /></div>
        </CardContent>
      </Card>

      <div className="mb-6"><StageVisual job={job} status={shownStatus} /></div>

      {settled && job.status === "NEEDS_INVESTIGATION" && (
        <Card className="mb-6 border-amber-500/30"><CardContent className="pt-5 text-sm">
          <b>{tx("No charge.")}</b>{tx(" The bug could not be reproduced, so you receive this root-cause report free of cost. Add the requested details and click Retry, or contact support.")}
        </CardContent></Card>
      )}
      {settled && ["APPROVED", "PR_CREATED", "COMPLETED"].includes(job.status) && <PaymentCard job={job} onPaid={reload} />}
      {settled && paid && ["APPROVED", "PR_CREATED", "COMPLETED"].includes(job.status) && <ReviewCard jobId={job.id} />}
      {settled && job.status === "APPROVED" && (
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
          <Card className="gradient-border mb-6">
            <CardContent className="flex flex-col gap-3 pt-5 md:flex-row md:items-center">
              <div className="flex-1"><p className="font-display font-semibold">{tx("Fix approved. Choose how to receive it.")}</p><p className="text-sm text-muted-foreground">{paid ? "Nothing is merged or deployed automatically." : "Pay the invoice above to unlock the patched project, pull request and delivery."}</p></div>
              <Button variant="outline" onClick={() => download(`/api/jobs/${job.id}/patch`, `${job.id}.patch`)}><Download className="h-4 w-4" />{tx("Patch file")}</Button>
              <Button variant="outline" disabled={!paid} onClick={() => download(`/api/jobs/${job.id}/patched-project`, `${job.id}-fixed.zip`)}><FileArchive className="h-4 w-4" />{tx("Patched project ZIP")}</Button>
              <Button disabled={!paid} loading={busy === "pr"} onClick={() => act("pr", () => api.post(`/api/jobs/${job.id}/pull-request`), "Pull request created")}><GitPullRequest className="h-4 w-4" />{tx("Create GitHub PR")}</Button>
              <Button variant="success" disabled={!paid} loading={busy === "done"} onClick={() => act("done", () => api.post(`/api/jobs/${job.id}/complete`), "Marked as delivered")}><PackageCheck className="h-4 w-4" />{tx("Mark delivered")}</Button>
            </CardContent>
          </Card>
        </motion.div>
      )}
      {job.pr_url && (
        <Card className="mb-6"><CardContent className="flex flex-wrap items-center gap-3 pt-5 text-sm">
          <GitPullRequest className="h-4 w-4 text-violet-400" />{tx("Pull request ")}<a href={job.pr_url} target="_blank" rel="noreferrer" className="text-primary hover:underline">#{job.pr_number}</a>
          <Badge tone={job.pr_state === "merged" ? "success" : "info"}>{job.pr_state}</Badge><span className="font-mono text-xs text-muted-foreground">{job.pr_branch} · {job.commit_sha?.slice(0, 10)}</span>
          <Button size="sm" variant="ghost" loading={busy === "prs"} onClick={() => act("prs", () => api.post(`/api/jobs/${job.id}/pull-request/refresh`), "PR status refreshed")}><RefreshCw className="h-3.5 w-3.5" />{tx("Refresh status")}</Button>
        </CardContent></Card>
      )}

      <Tabs<Tab> value={tab} onChange={setTab} className="mb-4" tabs={[
        { value: "overview", label: "Overview" }, { value: "changes", label: "Code changes", count: job.code_changes.length },
        { value: "tests", label: "Tests", count: job.test_results.length }, { value: "report", label: "Verification" },
        { value: "timeline", label: "Timeline", count: job.events.length }]} />

      <motion.div key={tab} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
        {tab === "overview" && (
          <div className="grid gap-4 xl:grid-cols-2">
            <div className="space-y-4"><InjectionCard job={job} /><BugRegionCard job={job} /><AnalysisCard job={job} /><IssueCard job={job} /></div>
            <div className="space-y-4"><QualityCard job={job} /><RepairSearchCard job={job} /><TwinCard job={job} /></div>
          </div>
        )}
        {tab === "changes" && <ChangesPanel job={job} />}
        {tab === "tests" && <TestsPanel job={job} />}
        {tab === "report" && (
          <div className="space-y-3">
            <ReportCard job={job} />
            <QualityCard job={job} />
            {job.report && <Button variant="outline" onClick={() => download(`/api/jobs/${job.id}/report`, `${job.id}-verification.json`)}><FileJson className="h-4 w-4" />{tx("Download evidence pack (JSON)")}</Button>}
          </div>
        )}
        {tab === "timeline" && <Card><CardContent className="pt-6"><Timeline job={job} /></CardContent></Card>}
      </motion.div>
    </div>
  );
}
