import { t as tx } from "@/lib/i18n";
/**
 * Animated repair workflow. Everything shown here is derived from real backend job state:
 * the tracker only advances through statuses that appear in the job's event history, and the
 * success animation only renders when a VERIFIED verification report exists.
 */
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { AlertTriangle, Bot, Boxes, Bug, Check, CheckCircle2, CircleDashed, Cpu, FlaskConical, Loader2, Lock,
  MemoryStick, Minus, Network, ShieldCheck, Sparkles, Terminal, X, XCircle } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { stageStates, WORKFLOW, type StageState } from "@/lib/status";
import type { JobDetail, JobStatus } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Twin3D } from "@/three";

const STATE_STYLE: Record<StageState, { ring: string; bg: string; text: string; line: string }> = {
  pending: { ring: "border-border", bg: "bg-muted/40", text: "text-muted-foreground", line: "bg-border" },
  processing: { ring: "border-electric-500", bg: "bg-electric-500/15", text: "text-electric-400", line: "bg-electric-500" },
  success: { ring: "border-emerald-500/70", bg: "bg-emerald-500/15", text: "text-emerald-400", line: "bg-emerald-500" },
  failed: { ring: "border-rose-500", bg: "bg-rose-500/15", text: "text-rose-400", line: "bg-rose-500" },
  warning: { ring: "border-amber-500", bg: "bg-amber-500/15", text: "text-amber-400", line: "bg-amber-500" },
  skipped: { ring: "border-dashed border-border", bg: "bg-transparent", text: "text-muted-foreground", line: "bg-border" },
};

/**
 * Paces the display through the statuses the backend actually reached (min dwell per stage), so fast
 * jobs remain readable. It can lag behind the backend but never runs ahead of it.
 */
export function usePacedStatus(job: JobDetail | null, dwellMs = 1300): { status: JobStatus | null; reached: string[]; skip: () => void; caughtUp: boolean } {
  const reduce = useReducedMotion();
  const sequence = useMemo(() => {
    if (!job) return [] as JobStatus[];
    const seq: JobStatus[] = [];
    for (const e of job.events) {
      const s = e.status as JobStatus;
      if (seq[seq.length - 1] !== s) seq.push(s);
    }
    if (seq[seq.length - 1] !== job.status) seq.push(job.status);
    return seq;
  }, [job]);
  const seqKey = sequence.join(",");
  const [idx, setIdx] = useState(0);
  const [skipped, setSkipped] = useState(false);
  const startedAt = useRef<number | null>(null);
  const firstLoad = useRef(true);

  useEffect(() => {
    // Jobs that were already finished when the page opened are shown immediately.
    if (firstLoad.current && job) {
      firstLoad.current = false;
      // Only animate jobs that were still running when the page opened; finished jobs show instantly.
      if (!["SUBMITTED", "ANALYZING", "TWIN_CREATED", "REPRODUCING", "FIX_GENERATED", "TESTING"].includes(job.status)) {
        setSkipped(true);
      }
    }
  }, [job]);

  useEffect(() => {
    if (skipped || reduce) {
      setIdx(Math.max(0, sequence.length - 1));
      return;
    }
    if (startedAt.current === null && sequence.length) startedAt.current = Date.now();
    // Derive the shown step from elapsed time, so throttled background timers can never stall the tracker.
    const tick = () => {
      const elapsed = Date.now() - (startedAt.current ?? Date.now());
      setIdx(Math.min(sequence.length - 1, Math.max(0, Math.floor(elapsed / dwellMs))));
    };
    tick();
    const t = setInterval(tick, 250);
    return () => clearInterval(t);
    // depend on the sequence contents, not the array identity (it is rebuilt on every poll)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seqKey, skipped, reduce, dwellMs]);

  const shown = sequence.length ? sequence[Math.min(idx, sequence.length - 1)] : null;
  return { status: shown, reached: sequence.slice(0, idx + 1), skip: () => setSkipped(true), caughtUp: idx >= sequence.length - 1 };
}

export function WorkflowTracker({ status, reached, compact }: { status: JobStatus; reached: string[]; compact?: boolean }) {
  const states = stageStates(status, reached);
  return (
    <div className={cn("relative", compact ? "" : "py-2")}>
      <ol className="grid grid-cols-1 gap-3 sm:grid-cols-3 lg:grid-cols-9 lg:gap-0">
        {WORKFLOW.map((st, i) => {
          const s = states[i];
          const sty = STATE_STYLE[s];
          const Icon = s === "success" ? Check : s === "failed" ? X : s === "warning" ? AlertTriangle : s === "skipped" ? Minus : st.icon;
          return (
            <li key={st.key} className="relative flex items-center gap-3 lg:flex-col lg:gap-2 lg:text-center">
              {i < WORKFLOW.length - 1 && (
                <div className="absolute left-[calc(50%+22px)] right-[calc(-50%+22px)] top-5 hidden h-0.5 overflow-hidden rounded bg-border lg:block">
                  <motion.div className={cn("h-full", sty.line)} initial={{ width: 0 }}
                    animate={{ width: s === "success" ? "100%" : s === "processing" ? "40%" : "0%" }} transition={{ duration: 0.7, ease: "easeOut" }} />
                </div>
              )}
              <div className="relative">
                {s === "processing" && <span className="absolute inset-0 animate-pulse-ring rounded-full border-2 border-electric-500" />}
                <motion.div layout className={cn("relative flex h-10 w-10 items-center justify-center rounded-full border-2 transition-colors duration-500", sty.ring, sty.bg)}
                  animate={s === "processing" ? { scale: [1, 1.06, 1] } : { scale: 1 }} transition={s === "processing" ? { repeat: Infinity, duration: 1.6 } : {}}>
                  <AnimatePresence mode="wait">
                    <motion.span key={s} initial={{ scale: 0, rotate: -90 }} animate={{ scale: 1, rotate: 0 }} exit={{ scale: 0 }} transition={{ type: "spring", stiffness: 500, damping: 25 }}>
                      <Icon className={cn("h-4 w-4", sty.text)} />
                    </motion.span>
                  </AnimatePresence>
                </motion.div>
              </div>
              <div className="lg:px-1">
                <p className={cn("text-xs font-semibold leading-tight", s === "pending" || s === "skipped" ? "text-muted-foreground" : "text-foreground")}>{tx(st.label)}</p>
                {!compact && <p className={cn("mt-0.5 text-[10.5px] capitalize", sty.text)}>{tx(s === "processing" ? "in progress" : s === "skipped" ? "not needed" : s)}</p>}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/* ------------------------------------------------------------------ stage visuals */
function Panel({ children, className, glow }: { children: React.ReactNode; className?: string; glow?: string }) {
  return (
    <div className={cn("relative flex min-h-[300px] items-center justify-center overflow-hidden rounded-xl border bg-navy-950 text-slate-200", className)}>
      <div className="grid-bg absolute inset-0 opacity-[0.12]" />
      {glow && <div className={cn("absolute h-64 w-64 rounded-full blur-3xl", glow)} />}
      <div className="relative z-10 w-full p-6">{children}</div>
    </div>
  );
}

function Caption({ icon: Icon, title, sub, tone = "text-electric-300" }: { icon: any; title: string; sub?: string; tone?: string }) {
  return (
    <div className="mb-5 flex items-center gap-3">
      <div className={cn("flex h-9 w-9 items-center justify-center rounded-lg border border-white/10 bg-white/5", tone)}><Icon className="h-4 w-4" /></div>
      <div>
        <p className="font-display text-sm font-semibold text-white">{title}</p>
        {sub && <p className="text-xs text-slate-400">{sub}</p>}
      </div>
    </div>
  );
}

/** Lines shown in the analysis panel: this job's own isolated code, else its own error log. Never sample code. */
function analysisLines(job: JobDetail): { lines: string[]; numbered: number[] | null } {
  const region = job.localization?.regions?.[0];
  if (region?.code?.length) return { lines: region.code.slice(0, 8).map((c) => c.text), numbered: region.code.slice(0, 8).map((c) => c.line) };
  const log = (job.issue?.error_log || "").split("\n").map((l) => l.trimEnd()).filter((l) => l.trim());
  if (log.length) return { lines: log.slice(-6).map((l) => (l.length > 110 ? l.slice(0, 107) + "..." : l)), numbered: null };
  return { lines: [], numbered: null };
}

function AnalysisVisual({ job }: { job: JobDetail }) {
  const regionFiles = (job.localization?.regions ?? []).map((r) => r.file);
  const files = job.analysis?.affected_files?.length ? job.analysis.affected_files : [...new Set(regionFiles)];
  const { lines: code, numbered } = analysisLines(job);
  if (job.job_type === "security_patch") {
    return (
      <Panel glow="bg-electric-500/20">
        <Caption icon={ShieldCheck} title={tx("Checking dependencies for known vulnerabilities")} sub={tx("Reading requirements files and matching versions against security advisories")} />
      </Panel>
    );
  }
  return (
    <Panel glow="bg-electric-500/20">
      <Caption icon={Bot} title={job.demo_mode ? "AI engine is analyzing the error" : "Cloud AI is analyzing the error"} sub="Reading stack traces, locating suspicious functions" />
      <div className="grid gap-4 md:grid-cols-[1fr_auto]">
        <div className="relative overflow-hidden rounded-lg border border-white/10 bg-black/30 p-4 font-mono text-[12px]">
          {code.length === 0 && <p className="text-slate-500">{tx("Reading the bug report and the project files…")}</p>}
          {code.map((l, i) => (
            <motion.div key={i} initial={{ opacity: 0.25 }} animate={{ opacity: [0.25, 1, 0.45] }} transition={{ delay: i * 0.25, duration: 1.6, repeat: Infinity, repeatDelay: 1 }} className="whitespace-pre">
              <span className="mr-3 text-slate-600">{numbered ? numbered[i] : i + 1}</span>{l}
            </motion.div>
          ))}
          <div className="pointer-events-none absolute inset-x-0 top-0 h-10 animate-scan bg-gradient-to-b from-transparent via-electric-400/25 to-transparent" />
        </div>
        <div className="flex flex-col items-center justify-center gap-3">
          <div className="relative h-20 w-20">
            <div className="absolute inset-0 animate-spin-slow rounded-full border-2 border-dashed border-electric-400/50" />
            <motion.div className="absolute inset-3 rounded-full bg-gradient-to-br from-electric-500 to-violet-600" animate={{ scale: [1, 1.12, 1], opacity: [0.8, 1, 0.8] }} transition={{ repeat: Infinity, duration: 1.8 }} />
            <Sparkles className="absolute inset-0 m-auto h-6 w-6 text-white" />
          </div>
          <div className="space-y-1 text-center text-[11px] text-slate-400">
            {files.slice(0, 3).map((f, i) => (
              <motion.p key={f} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.4 + i * 0.3 }} className="font-mono">{f}</motion.p>
            ))}
          </div>
        </div>
      </div>
    </Panel>
  );
}

function TwinVisual({ job }: { job: JobDetail }) {
  const t = job.twin;
  const layers = ["Application code (filtered)", "Synthetic data & dummy secrets", `Mocks: ${t?.mocks?.map((m) => m.dependency).join(", ") || "external services"}`, "Network guard: outbound blocked"];
  return (
    <Panel glow="bg-violet-500/20">
      <Caption icon={Boxes} title={`Error Twin ${t?.twin_id ?? ""} being prepared`} sub={t ? `${t.runner === "docker" ? "Docker container" : "Restricted local sandbox"} · ${t.files_copied} files · ${t.files_excluded.length} excluded` : "Isolated, temporary environment"} tone="text-violet-300" />
      <div className="grid items-center gap-6 md:grid-cols-[1fr_1.2fr]">
        <div className="relative mx-auto h-56 w-full max-w-sm">
          <Twin3D fallback={<div className="relative mx-auto h-48 w-48">{layers.map((_, i) => (
            <div key={i} className="absolute inset-x-0 mx-auto h-12 w-40 rounded-xl border border-violet-400/40 bg-gradient-to-r from-violet-600/30 to-electric-500/30" style={{ bottom: i * 34 }} />))}</div>} />
        </div>
        <div className="hidden">
          {layers.map((_, i) => (
            <motion.div key={i} className="absolute inset-x-0 mx-auto h-12 w-40 rounded-xl border border-violet-400/40 bg-gradient-to-r from-violet-600/30 to-electric-500/30 backdrop-blur"
              style={{ bottom: i * 34 }} initial={{ opacity: 0, y: -60, rotateX: 50 }} animate={{ opacity: 1, y: 0, rotateX: 50 }} transition={{ delay: i * 0.35, type: "spring", stiffness: 120 }} />
          ))}
          <motion.div className="absolute -right-2 top-0 flex h-9 w-9 items-center justify-center rounded-full bg-emerald-500/20 ring-1 ring-emerald-400/50" initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ delay: 1.6, type: "spring" }}>
            <Lock className="h-4 w-4 text-emerald-300" />
          </motion.div>
        </div>
        <div className="space-y-2">
          {layers.map((l, i) => (
            <motion.div key={l} initial={{ opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.2 + i * 0.35 }} className="flex items-center gap-2 rounded-md border border-white/10 bg-white/[0.03] px-3 py-2 text-xs">
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />{l}
            </motion.div>
          ))}
          {t && (
            <div className="flex flex-wrap gap-2 pt-1 text-[11px] text-slate-400">
              <span className="flex items-center gap-1"><Network className="h-3 w-3" />{t.network}</span>
              <span className="flex items-center gap-1"><Cpu className="h-3 w-3" />{t.cpu_limit}</span>
              <span className="flex items-center gap-1"><MemoryStick className="h-3 w-3" />{t.memory_limit}</span>
            </div>
          )}
        </div>
      </div>
    </Panel>
  );
}

function ReproVisual({ job }: { job: JobDetail }) {
  const before = job.test_results.find((t) => t.phase === "before" && t.suite === "reproduction");
  const reproduced = before && before.executed && before.outcome !== "passed";
  const lines = before ? before.log.split("\n").filter((l) => /Error|assert|FAILED|failed|passed|PASSED/.test(l)).slice(-7)
    : ["$ pytest tests/test_fd_reproduction.py", "collecting ..."];
  return (
    <Panel glow={reproduced ? "bg-rose-500/20" : "bg-electric-500/15"}>
      <Caption icon={Bug} title={reproduced ? "Bug reproduced inside the twin" : "Running the reproduction test"} sub="A failing test must reproduce the reported error before any fix is attempted" tone={reproduced ? "text-rose-300" : "text-electric-300"} />
      <div className="overflow-hidden rounded-lg border border-white/10 bg-black/40">
        <div className="flex items-center gap-1.5 border-b border-white/10 px-3 py-2">
          <span className="h-2.5 w-2.5 rounded-full bg-rose-500/70" /><span className="h-2.5 w-2.5 rounded-full bg-amber-500/70" /><span className="h-2.5 w-2.5 rounded-full bg-emerald-500/70" />
          <Terminal className="ml-2 h-3.5 w-3.5 text-slate-500" /><span className="text-[11px] text-slate-500">{tx("error-twin · pytest")}</span>
        </div>
        <div className="space-y-0.5 p-4 font-mono text-[12px]">
          {lines.map((l, i) => (
            <motion.p key={i} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.18 }}
              className={cn("truncate", /Error|FAILED|failed|assert/.test(l) ? "text-rose-300" : "text-slate-300")}>{l}</motion.p>
          ))}
          {!before && <motion.span className="inline-block h-4 w-2 bg-slate-300" animate={{ opacity: [1, 0] }} transition={{ repeat: Infinity, duration: 0.8 }} />}
        </div>
      </div>
      {reproduced && (
        <motion.div initial={{ scale: 0.8, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className="mt-4 flex items-center gap-2 text-sm text-rose-300">
          <motion.span animate={{ scale: [1, 1.25, 1] }} transition={{ repeat: Infinity, duration: 1.2 }}><XCircle className="h-5 w-5" /></motion.span>
          {before!.failed + before!.errors}{tx(" failing test(s) confirm the bug exists in the original code")}
        </motion.div>
      )}
    </Panel>
  );
}

function FixVisual({ job }: { job: JobDetail }) {
  const change = job.code_changes[0];
  const lines = change ? change.diff.split("\n").filter((l) => !l.startsWith("---") && !l.startsWith("+++") && !l.startsWith("@@")).slice(0, 14) : [];
  return (
    <Panel glow="bg-emerald-500/15">
      <Caption icon={Sparkles} title={change ? `Fix applied in the twin: ${change.file_path}` : "Generating a minimal code change"} sub={change ? `+${change.lines_added} / -${change.lines_removed} lines · production untouched` : "Guarded: ≤3 files, ≤60 lines, no tests or dependency edits"} tone="text-emerald-300" />
      <div className="overflow-hidden rounded-lg border border-white/10 bg-black/40 p-3 font-mono text-[12px]">
        {lines.length === 0 && <Loader2 className="mx-auto h-5 w-5 animate-spin text-slate-500" />}
        {lines.map((l, i) => {
          const add = l.startsWith("+"); const del = l.startsWith("-");
          return (
            <motion.div key={i} initial={{ opacity: 0, clipPath: "inset(0 100% 0 0)" }} animate={{ opacity: 1, clipPath: "inset(0 0% 0 0)" }}
              transition={{ delay: i * 0.12, duration: add ? 0.6 : 0.25, ease: "linear" }}
              className={cn("whitespace-pre rounded-sm px-2", add && "bg-emerald-500/15 text-emerald-200", del && "bg-rose-500/15 text-rose-200 line-through decoration-rose-400/50", !add && !del && "text-slate-400")}>
              {l || " "}
            </motion.div>
          );
        })}
      </div>
    </Panel>
  );
}

function TestingVisual({ job }: { job: JobDetail }) {
  const before = job.test_results.filter((t) => t.phase === "before");
  const after = job.test_results.filter((t) => t.phase === "after");
  const names = before.flatMap((r) => r.tests.map((t) => ({ name: t.name, suite: r.suite })));
  const afterMap = new Map(after.flatMap((r) => r.tests.map((t) => [t.name, t.outcome] as const)));
  return (
    <Panel glow="bg-electric-500/15">
      <Caption icon={FlaskConical} title="Automated verification" sub="Same reproduction test + full regression suite, after the fix" />
      <div className="scrollbar-thin grid max-h-[230px] gap-1.5 overflow-auto pr-1 sm:grid-cols-2">
        {names.map((t, i) => {
          const outcome = afterMap.get(t.name);
          const state = outcome ? (outcome === "passed" ? "passed" : "failed") : "running";
          return (
            <motion.div key={t.name + i} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05 }}
              className="flex items-center gap-2 rounded-md border border-white/10 bg-white/[0.03] px-2.5 py-1.5 text-[11.5px]">
              {state === "running" && <Loader2 className="h-3.5 w-3.5 animate-spin text-electric-300" />}
              {state === "passed" && <motion.span initial={{ scale: 0 }} animate={{ scale: 1 }}><CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" /></motion.span>}
              {state === "failed" && <XCircle className="h-3.5 w-3.5 text-rose-400" />}
              <span className="truncate font-mono">{t.name}</span>
              {t.suite === "reproduction" && <span className="ml-auto rounded bg-violet-500/20 px-1.5 text-[9px] text-violet-200">{tx("repro")}</span>}
            </motion.div>
          );
        })}
        {names.length === 0 && <p className="text-xs text-slate-400"><CircleDashed className="mr-1 inline h-3 w-3" />{tx("Waiting for test inventory…")}</p>}
      </div>
    </Panel>
  );
}

function SuccessVisual({ job }: { job: JobDetail }) {
  const r = job.report!;
  const reg = r.regression_after as { passed?: number; total?: number };
  return (
    <Panel glow="bg-emerald-500/25">
      <div className="flex flex-col items-center text-center">
        <div className="relative mb-5 h-24 w-24">
          <motion.div className="absolute inset-0 rounded-full bg-emerald-500/20" initial={{ scale: 0 }} animate={{ scale: [0, 1.4, 1] }} transition={{ duration: 0.8 }} />
          <motion.svg viewBox="0 0 52 52" className="absolute inset-0">
            <motion.circle cx="26" cy="26" r="24" fill="none" stroke="#34d399" strokeWidth="2.5" initial={{ pathLength: 0 } as any} animate={{ pathLength: 1 } as any} transition={{ duration: 0.7 }} />
            <motion.path d="M15 27 l7 7 l15 -16" fill="none" stroke="#34d399" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round"
              initial={{ pathLength: 0 } as any} animate={{ pathLength: 1 } as any} transition={{ delay: 0.6, duration: 0.45 }} />
          </motion.svg>
        </div>
        <motion.h3 initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.9 }} className="font-display text-xl font-bold text-white">{tx("Fix verified")}</motion.h3>
        <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.1 }} className="mt-1 max-w-md text-sm text-slate-300">{r.summary}</motion.p>
        <div className="mt-5 grid w-full max-w-lg grid-cols-3 gap-2 text-xs">
          {[["Before fix", r.repro_before, "text-rose-300"], ["After fix", r.repro_after, "text-emerald-300"], ["Regression", `${reg.passed ?? 0}/${reg.total ?? 0}`, "text-emerald-300"]].map(([k, v, c], i) => (
            <motion.div key={k} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.2 + i * 0.12 }} className="rounded-lg border border-white/10 bg-white/[0.04] p-3">
              <p className="text-slate-400">{k}</p><p className={cn("mt-1 font-semibold capitalize", c)}>{v}</p>
            </motion.div>
          ))}
        </div>
      </div>
    </Panel>
  );
}

function ProblemVisual({ job, status }: { job: JobDetail; status: JobStatus }) {
  const failed = status === "FAILED";
  return (
    <Panel glow={failed ? "bg-rose-500/20" : "bg-amber-500/20"}>
      <div className="flex flex-col items-center text-center">
        <motion.div initial={{ scale: 0 }} animate={{ scale: 1 }} className={cn("mb-4 flex h-16 w-16 items-center justify-center rounded-full", failed ? "bg-rose-500/15" : "bg-amber-500/15")}>
          {failed ? <XCircle className="h-8 w-8 text-rose-400" /> : <AlertTriangle className="h-8 w-8 text-amber-400" />}
        </motion.div>
        <h3 className="font-display text-xl font-bold text-white">{failed ? "Repair failed" : "Needs human investigation"}</h3>
        <p className="mt-2 max-w-xl whitespace-pre-line text-sm text-slate-300">{failed ? job.error_message : job.investigation_notes}</p>
        <p className="mt-3 text-xs text-slate-500">{tx("No fix has been claimed. The original application is unchanged.")}</p>
      </div>
    </Panel>
  );
}

function NoChangeVisual({ job }: { job: JobDetail }) {
  const last = [...job.events].reverse().find((e) => e.level === "success" || e.status === "COMPLETED");
  return (
    <Panel glow="bg-emerald-500/10">
      <div className="text-center">
        <ShieldCheck className="mx-auto mb-3 h-10 w-10 text-emerald-400" />
        <p className="font-display text-lg font-semibold text-white">{tx(job.job_type === "security_patch" ? "Check complete: nothing to upgrade" : "Finished without code changes")}</p>
        <p className="mx-auto mt-1 max-w-xl text-sm text-slate-400">{last?.message}</p>
        <p className="mt-2 text-xs text-slate-500">{tx("No code was changed and no fix was delivered. Nothing was charged.")}</p>
      </div>
    </Panel>
  );
}

export function StageVisual({ job, status }: { job: JobDetail; status: JobStatus }) {
  const view = (() => {
    switch (status) {
      case "SUBMITTED":
      case "ANALYZING": return <AnalysisVisual job={job} />;
      case "TWIN_CREATED": return <TwinVisual job={job} />;
      case "REPRODUCING": return <ReproVisual job={job} />;
      case "FIX_GENERATED": return <FixVisual job={job} />;
      case "TESTING": return <TestingVisual job={job} />;
      case "FAILED":
      case "NEEDS_INVESTIGATION": return <ProblemVisual job={job} status={status} />;
      case "REJECTED": return (
        <Panel><div className="text-center"><ShieldCheck className="mx-auto mb-3 h-10 w-10 text-slate-400" /><p className="font-display text-lg font-semibold text-white">{tx("Fix rejected")}</p>
          <p className="mt-1 text-sm text-slate-400">{tx("Your application was left unchanged. Feedback was recorded.")}</p></div></Panel>);
      default:
        if (job.report?.status === "VERIFIED") return <SuccessVisual job={job} />;
        if (status === "COMPLETED") return <NoChangeVisual job={job} />;
        return <AnalysisVisual job={job} />;
    }
  })();
  return (
    <AnimatePresence mode="wait">
      <motion.div key={status} initial={{ opacity: 0, y: 10, scale: 0.99 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -10, scale: 0.99 }} transition={{ duration: 0.35 }}>
        {view}
      </motion.div>
    </AnimatePresence>
  );
}
