import { t as tx } from "@/lib/i18n";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowLeft, Download, ShieldCheck, ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { PageHeader } from "@/components/common";
import { AnalysisCard, ChangesPanel, InjectionCard, IssueCard, ReportCard, SecurityWarnings, TestsPanel } from "@/components/jobPanels";
import { Badge, Button, Card, CardContent, Dialog, ErrorState, Field, Skeleton, StatusBadge, Textarea } from "@/components/ui";
import { api, download, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { JobDetail } from "@/lib/types";

/** Dedicated customer approval page. */
export default function Review() {
  const { id } = useParams();
  const nav = useNavigate();
  const { data: job, error, loading, reload } = useApi<JobDetail>(`/api/jobs/${id}`);
  const [rejecting, setRejecting] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [celebrate, setCelebrate] = useState(false);

  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (loading || !job) return <div className="space-y-4"><Skeleton className="h-12 w-96" /><Skeleton className="h-96" /></div>;
  const waiting = job.status === "WAITING_FOR_APPROVAL";

  const approve = async () => {
    setBusy("approve");
    try {
      await api.post(`/api/jobs/${job.id}/approve`, { comment });
      setCelebrate(true);
      toast.success("Fix approved");
      setTimeout(() => nav(`/app/jobs/${job.id}`), 1400);
    } catch (e) { toast.error(errorMessage(e)); setBusy(null); }
  };
  const reject = async () => {
    setBusy("reject");
    try {
      await api.post(`/api/jobs/${job.id}/reject`, { feedback });
      toast.success("Fix rejected. Your application is unchanged.");
      nav(`/app/jobs/${job.id}`);
    } catch (e) { toast.error(errorMessage(e)); setBusy(null); }
  };

  return (
    <div className="pb-28">
      <Link to={`/app/jobs/${job.id}`} className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="h-4 w-4" />{tx("Back to job")}</Link>
      <PageHeader eyebrow="Customer approval" title="Review the proposed fix" description={`${job.id} · ${job.project_name}. Approving lets you download the patch or open a pull request. Nothing is merged or deployed automatically.`}
        actions={<StatusBadge status={job.status} />} />

      <div className="grid gap-4 xl:grid-cols-[1.25fr_1fr]">
        <div className="space-y-4">
          <ReportCard job={job} />
          <div><h3 className="mb-2 font-display font-semibold">{tx("Before-and-after code differences")}</h3><ChangesPanel job={job} /></div>
          <div><h3 className="mb-2 font-display font-semibold">{tx("Test results")}</h3><TestsPanel job={job} /></div>
        </div>
        <div className="space-y-4">
          <InjectionCard job={job} />
          <SecurityWarnings job={job} />
          <AnalysisCard job={job} />
          <IssueCard job={job} />
        </div>
      </div>

      {waiting && (
        <motion.div initial={{ y: 80 }} animate={{ y: 0 }} transition={{ type: "spring", stiffness: 260, damping: 30, delay: 0.3 }}
          className="glass fixed inset-x-0 bottom-0 z-40 border-t lg:left-64">
          <div className="mx-auto flex max-w-[1400px] flex-col gap-3 px-4 py-4 md:flex-row md:items-center md:px-8">
            <div className="flex flex-1 items-center gap-2 text-sm"><ShieldCheck className="h-5 w-5 text-emerald-500" /><span><b>{job.report?.status}</b>: {job.report?.summary}</span></div>
            <input value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Optional approval note" className="h-10 rounded-md border bg-background/70 px-3 text-sm md:w-64" />
            <Button variant="outline" onClick={() => download(`/api/jobs/${job.id}/patch`, `${job.id}.patch`)}><Download className="h-4 w-4" />{tx("Preview patch")}</Button>
            <Button variant="danger" onClick={() => setRejecting(true)}><ThumbsDown className="h-4 w-4" />{tx("Reject fix")}</Button>
            <Button variant="success" size="lg" loading={busy === "approve"} onClick={approve}><ThumbsUp className="h-4 w-4" />{tx("Approve fix")}</Button>
          </div>
        </motion.div>
      )}
      {!waiting && <Card><CardContent className="pt-5 text-sm text-muted-foreground">{tx("This job is ")}<b>{job.status}</b>{tx("; it is not waiting for approval.")}</CardContent></Card>}

      <Dialog open={rejecting} onClose={() => setRejecting(false)} title="Reject this fix?" description="Your original application stays unchanged. Tell us what was wrong so the next attempt is better.">
        <Field label="Feedback"><Textarea value={feedback} onChange={(e) => setFeedback(e.target.value)} placeholder="e.g. empty coupons should raise a validation error instead" /></Field>
        <div className="mt-4 flex justify-end gap-2"><Button variant="ghost" onClick={() => setRejecting(false)}>{tx("Cancel")}</Button><Button variant="danger" loading={busy === "reject"} onClick={reject}>{tx("Reject fix")}</Button></div>
      </Dialog>

      <AnimatePresence>
        {celebrate && (
          <motion.div className="fixed inset-0 z-50 flex items-center justify-center bg-navy-950/60 backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
            <motion.div initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 260, damping: 18 }} className="rounded-2xl border bg-card p-10 text-center">
              <motion.svg viewBox="0 0 52 52" className="mx-auto h-20 w-20">
                <motion.circle cx="26" cy="26" r="24" fill="none" stroke="#10b981" strokeWidth="2.5" initial={{ pathLength: 0 } as any} animate={{ pathLength: 1 } as any} transition={{ duration: 0.6 }} />
                <motion.path d="M15 27 l7 7 l15 -16" fill="none" stroke="#10b981" strokeWidth="3.5" strokeLinecap="round" initial={{ pathLength: 0 } as any} animate={{ pathLength: 1 } as any} transition={{ delay: 0.5, duration: 0.4 }} />
              </motion.svg>
              <p className="mt-4 font-display text-xl font-bold">{tx("Fix approved")}</p>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
