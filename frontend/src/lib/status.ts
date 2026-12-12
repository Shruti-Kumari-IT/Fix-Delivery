import {
  AlertTriangle, BadgeCheck, Bot, Boxes, Bug, CheckCircle2, CircleDashed, ClipboardCheck, Code2, FlaskConical,
  GitPullRequest, PackageCheck, Search, ShieldCheck, ThumbsDown, ThumbsUp, Wrench, XCircle, type LucideIcon,
} from "lucide-react";
import type { JobStatus } from "./types";

export type Tone = "neutral" | "info" | "processing" | "success" | "warning" | "danger" | "violet";

export const STATUS_META: Record<JobStatus, { label: string; tone: Tone; icon: LucideIcon }> = {
  SUBMITTED: { label: "Submitted", tone: "neutral", icon: CircleDashed },
  ANALYZING: { label: "Analyzing", tone: "processing", icon: Bot },
  TWIN_CREATED: { label: "Twin created", tone: "processing", icon: Boxes },
  REPRODUCING: { label: "Reproducing", tone: "processing", icon: Bug },
  FIX_GENERATED: { label: "Fix generated", tone: "processing", icon: Code2 },
  TESTING: { label: "Testing", tone: "processing", icon: FlaskConical },
  VERIFIED: { label: "Verified", tone: "success", icon: BadgeCheck },
  NEEDS_INVESTIGATION: { label: "Needs investigation", tone: "warning", icon: AlertTriangle },
  FAILED: { label: "Failed", tone: "danger", icon: XCircle },
  WAITING_FOR_APPROVAL: { label: "Awaiting approval", tone: "violet", icon: ClipboardCheck },
  APPROVED: { label: "Approved", tone: "success", icon: ThumbsUp },
  REJECTED: { label: "Rejected", tone: "neutral", icon: ThumbsDown },
  PR_CREATED: { label: "PR created", tone: "success", icon: GitPullRequest },
  COMPLETED: { label: "Delivered", tone: "success", icon: PackageCheck },
};

export const TONE_CLASSES: Record<Tone, string> = {
  neutral: "bg-muted text-muted-foreground border-border",
  info: "bg-sky-500/10 text-sky-600 dark:text-sky-300 border-sky-500/25",
  processing: "bg-electric-500/10 text-electric-600 dark:text-electric-300 border-electric-500/30",
  success: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-300 border-emerald-500/25",
  warning: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/30",
  danger: "bg-rose-500/10 text-rose-600 dark:text-rose-300 border-rose-500/30",
  violet: "bg-violet-500/10 text-violet-600 dark:text-violet-300 border-violet-500/30",
};

export const ACTIVE: JobStatus[] = ["SUBMITTED", "ANALYZING", "TWIN_CREATED", "REPRODUCING", "FIX_GENERATED", "TESTING"];
export const isActive = (s: JobStatus) => ACTIVE.includes(s);

/** The customer-facing delivery workflow (section F of the spec). */
export const WORKFLOW: { key: string; label: string; icon: LucideIcon; statuses: JobStatus[] }[] = [
  { key: "submitted", label: "Issue Submitted", icon: CircleDashed, statuses: ["SUBMITTED"] },
  { key: "analysis", label: "AI Analysis", icon: Search, statuses: ["ANALYZING"] },
  { key: "twin", label: "Error Twin Creation", icon: Boxes, statuses: ["TWIN_CREATED"] },
  { key: "repro", label: "Bug Reproduction", icon: Bug, statuses: ["REPRODUCING"] },
  { key: "fix", label: "AI Code Fixing", icon: Wrench, statuses: ["FIX_GENERATED"] },
  { key: "testing", label: "Automated Testing", icon: FlaskConical, statuses: ["TESTING"] },
  { key: "verify", label: "Verification", icon: ShieldCheck, statuses: ["VERIFIED"] },
  { key: "approval", label: "Customer Approval", icon: ClipboardCheck, statuses: ["WAITING_FOR_APPROVAL", "APPROVED", "REJECTED"] },
  { key: "delivered", label: "Fix Delivered", icon: CheckCircle2, statuses: ["PR_CREATED", "COMPLETED"] },
];

export type StageState = "pending" | "processing" | "success" | "failed" | "warning" | "skipped";

/**
 * Derive each stage's state from the job's real status and its event history.
 * A stage is only shown as successful once the backend has actually moved past it.
 */
export function stageStates(status: JobStatus, reachedStatuses: string[]): StageState[] {
  const stageOf = (s: string) => WORKFLOW.findIndex((st) => st.statuses.includes(s as JobStatus));
  if (status === "FAILED" || status === "NEEDS_INVESTIGATION") {
    const reachedIdx = reachedStatuses.map(stageOf).filter((i) => i >= 0);
    const last = reachedIdx.length ? Math.max(...reachedIdx) : 0;
    return WORKFLOW.map((_, i) =>
      i < last ? "success" : i === last ? (status === "FAILED" ? "failed" : "warning") : "pending");
  }
  const cur = stageOf(status);
  const doneStatuses: JobStatus[] = ["VERIFIED", "APPROVED", "COMPLETED", "PR_CREATED"];
  // A job that finished without ever producing a verified fix (e.g. a security check that found nothing to
  // upgrade) never went through reproduction, fixing or approval: those stages are "not needed", not "success".
  if (["APPROVED", "COMPLETED", "PR_CREATED"].includes(status) && !reachedStatuses.includes("VERIFIED")) {
    const worked = reachedStatuses.map(stageOf).filter((i) => i >= 0 && i < cur);
    const last = worked.length ? Math.max(...worked) : 0;
    return WORKFLOW.map((_, i) => (i <= last ? "success" : "skipped"));
  }
  return WORKFLOW.map((st, i) => {
    if (i < cur) return "success";
    if (i > cur) return "pending";
    if (status === "REJECTED") return "warning";
    return doneStatuses.includes(status) ? "success" : "processing";
  });
}
