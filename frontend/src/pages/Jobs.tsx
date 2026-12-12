import { t as tx } from "@/lib/i18n";
import { motion } from "framer-motion";
import { ClipboardCheck, ListChecks } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { PageHeader } from "@/components/common";
import { Badge, Button, Card, CardContent, EmptyState, ErrorState, Progress, SeverityBadge, Skeleton, StatusBadge, Tabs } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { isActive } from "@/lib/status";
import type { JobSummary } from "@/lib/types";
import { formatDuration, timeAgo } from "@/lib/utils";

const FILTERS = {
  all: "",
  active: "SUBMITTED,ANALYZING,TWIN_CREATED,REPRODUCING,FIX_GENERATED,TESTING",
  approval: "WAITING_FOR_APPROVAL",
  delivered: "APPROVED,PR_CREATED,COMPLETED",
  problems: "FAILED,NEEDS_INVESTIGATION,REJECTED",
} as const;
type F = keyof typeof FILTERS;

export function JobTable({ jobs }: { jobs: JobSummary[] }) {
  return (
    <div className="space-y-2">
      {jobs.map((j, i) => (
        <motion.div key={j.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(i * 0.03, 0.4) }}>
          <Link to={`/app/jobs/${j.id}`}>
            <Card hover className="p-4">
              <div className="flex flex-col gap-3 md:flex-row md:items-center">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2"><span className="font-mono text-xs text-muted-foreground">{j.id}</span>
                    {j.job_type === "security_patch" ? <Badge tone="violet">{tx("security patch")}</Badge> : <SeverityBadge severity={j.severity} />}
</div>
                  <p className="mt-1 truncate font-medium">{j.title}</p>
                  <p className="text-xs text-muted-foreground">{j.project_name} · {timeAgo(j.created_at)}{j.owner_email ? ` · ${j.owner_email}` : ""}</p>
                </div>
                <div className="w-full md:w-40">{isActive(j.status) ? <Progress value={j.progress} /> : <span className="text-xs text-muted-foreground">{formatDuration(j.duration_seconds)}</span>}</div>
                <StatusBadge status={j.status} />
              </div>
            </Card>
          </Link>
        </motion.div>
      ))}
    </div>
  );
}

export default function Jobs() {
  const [f, setF] = useState<F>("all");
  const { data, error, loading, reload } = useApi<JobSummary[]>(`/api/jobs${FILTERS[f] ? `?status=${FILTERS[f]}` : ""}`, { poll: (d) => (d?.some((j) => isActive(j.status)) ? 2500 : 10000) });
  return (
    <div>
      <PageHeader eyebrow="Tracking" title="Repair jobs" description="Every job with its real-time status. Statuses only advance when the backend completes a stage." />
      <Tabs<F> value={f} onChange={setF} className="mb-4" tabs={[{ value: "all", label: "All" }, { value: "active", label: "In progress" }, { value: "approval", label: "Awaiting approval" }, { value: "delivered", label: "Delivered" }, { value: "problems", label: "Needs attention" }]} />
      {error && <ErrorState message={error} onRetry={reload} />}
      {loading && <div className="space-y-2">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-20" />)}</div>}
      {!loading && data?.length === 0 && <EmptyState icon={ListChecks} title="No jobs here" description="Report an issue to create a repair job." action={<Link to="/app/issues/new"><Button>{tx("Report issue")}</Button></Link>} />}
      {data && <JobTable jobs={data} />}
    </div>
  );
}

export function Approvals() {
  const { data, error, loading, reload } = useApi<JobSummary[]>("/api/jobs?status=WAITING_FOR_APPROVAL", { poll: 8000 });
  return (
    <div>
      <PageHeader eyebrow="Your decision" title="Pending approvals" description="Verified fixes waiting for you. Review the evidence, then approve or reject." />
      {error && <ErrorState message={error} onRetry={reload} />}
      {loading && <Skeleton className="h-40" />}
      {!loading && data?.length === 0 && <EmptyState icon={ClipboardCheck} title="Nothing to approve" description="Verified fixes will appear here." />}
      <div className="grid gap-4 md:grid-cols-2">
        {data?.map((j, i) => (
          <motion.div key={j.id} initial={{ opacity: 0, scale: 0.98 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: i * 0.05 }}>
            <Card hover className="gradient-border">
              <CardContent className="pt-5">
                <div className="flex items-center justify-between"><span className="font-mono text-xs text-muted-foreground">{j.id}</span><StatusBadge status={j.status} /></div>
                <p className="mt-2 font-display font-semibold">{j.title}</p>
                <p className="text-xs text-muted-foreground">{j.project_name}{tx(" · verified in ")}{formatDuration(j.duration_seconds)}</p>
                <Link to={`/app/jobs/${j.id}/review`}><Button className="mt-4 w-full"><ClipboardCheck className="h-4 w-4" />{tx("Review fix")}</Button></Link>
              </CardContent>
            </Card>
          </motion.div>
        ))}
      </div>
    </div>
  );
}
