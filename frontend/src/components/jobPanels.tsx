import { t as tx } from "@/lib/i18n";
import { motion } from "framer-motion";
import { AlertTriangle, ArrowRight, BadgeCheck, Bot, Boxes, CheckCircle2, ClipboardCheck, Clock, Crosshair, FileCode2, FlaskConical, Info, Lock,
  ShieldAlert, ShieldCheck, Wrench, XCircle } from "lucide-react";
import { useState } from "react";
import type { BugRegion, JobDetail, TestRun } from "@/lib/types";
import { cn, formatDate, formatDuration } from "@/lib/utils";
import { CodeBlock, DiffViewer } from "./common";
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle } from "./ui";

export function AnalysisCard({ job }: { job: JobDetail }) {
  const a = job.analysis;
  if (!a) return null;
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2"><Bot className="h-4 w-4 text-electric-400" />{a.is_mock ? tx("Analysis") : tx("AI analysis")}</CardTitle>
          <div className="flex flex-wrap gap-1.5">
            {a.is_mock ? <Badge tone="info">{tx("Built-in engine · no AI")}</Badge> : <Badge tone="info">{tx("Cloud AI · ")}{a.model}</Badge>}
            {a.verified_by_tests ? <Badge tone="success"><BadgeCheck className="h-3 w-3" />{tx("Confirmed by tests")}</Badge> : <Badge tone="neutral">{tx("Unverified hypothesis")}</Badge>}
          </div>
        </div>
        <CardDescription>{a.error_summary}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <Section title="Root cause">{a.root_cause}</Section>
        <Section title="In plain language">{a.explanation}</Section>
        <Section title="Proposed solution">{a.proposed_solution}</Section>
        <div className="grid gap-4 md:grid-cols-2">
          <List title="Affected files" items={a.affected_files} mono />
          <List title="Affected functions" items={a.affected_functions} mono />
          <List title="Potential risks" items={a.potential_risks} />
          <List title="Recommended tests" items={a.recommended_tests} />
        </div>
        <div className="flex gap-4 text-xs text-muted-foreground">
          <span>{tx("Complexity: ")}<b className="capitalize text-foreground">{a.complexity}</b></span>
          <span>{tx("Confidence: ")}<b className="text-foreground">{Math.round(a.confidence * 100)}%</b></span>
        </div>
      </CardContent>
    </Card>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <div><p className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">{title}</p><p className="leading-relaxed">{children}</p></div>;
}
function List({ title, items, mono }: { title: string; items: string[]; mono?: boolean }) {
  return (
    <div>
      <p className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">{title}</p>
      <ul className="space-y-1">{items.map((x, i) => <li key={i} className={cn("flex gap-2", mono && "font-mono text-xs")}><ArrowRight className="mt-1 h-3 w-3 shrink-0 text-electric-400" />{x}</li>)}</ul>
    </div>
  );
}

export function InjectionCard({ job }: { job: JobDetail }) {
  if (!job.injection_findings?.length) return null;
  return (
    <Card className="border-amber-500/40 bg-amber-500/[0.04]">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-amber-600 dark:text-amber-300"><ShieldAlert className="h-4 w-4" />{tx("Hidden instructions detected in your report")}</CardTitle>
        <CardDescription>{tx("These lines looked like commands aimed at an AI. They were treated as untrusted data, never executed, and the fix guard blocks dangerous code regardless.")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-2">
        {job.injection_findings.map((f, i) => (
          <div key={i} className="rounded-md border border-amber-500/20 bg-background/60 p-2 text-xs">
            <div className="mb-1 flex gap-2"><Badge tone={f.severity === "high" ? "danger" : "warning"}>{f.rule}</Badge><span className="text-muted-foreground">{f.source}{tx(", line ")}{f.line}</span></div>
            <code className="block truncate font-mono">{f.snippet}</code>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

function scoreTone(score: number) {
  return score >= 0.8 ? "bg-rose-500" : score >= 0.5 ? "bg-amber-500" : "bg-sky-500";
}

function RegionView({ r, open, onToggle }: { r: BugRegion; open: boolean; onToggle: () => void }) {
  return (
    <div className="overflow-hidden rounded-lg border border-border/70">
      <button type="button" onClick={onToggle} className="flex w-full flex-wrap items-center gap-2 bg-muted/30 px-3 py-2 text-left text-xs hover:bg-muted/50">
        <span className={cn("flex h-5 w-5 items-center justify-center rounded-full text-[10px] font-bold text-white", r.rank === 1 ? "bg-rose-500" : "bg-slate-500")}>{r.rank}</span>
        <span className="font-mono font-medium">{r.file}</span>
        <span className="text-muted-foreground">::</span>
        <span className="font-mono">{r.function}</span>
        <span className="text-muted-foreground">{tx("lines ")}{r.start}–{r.end}</span>
        {r.stack_trace_hit && <Badge tone="info">{tx("in stack trace")}</Badge>}
        <span className="ml-auto flex items-center gap-2">
          <span className="h-1.5 w-20 overflow-hidden rounded-full bg-muted"><span className={cn("block h-full", scoreTone(r.score))} style={{ width: `${Math.round(r.score * 100)}%` }} /></span>
          <b className="tabular-nums">{r.score.toFixed(2)}</b>
        </span>
      </button>
      {open && (
        <pre className="overflow-x-auto bg-background/70 py-2 font-mono text-[11px] leading-5">
          {r.code.map((c) => {
            const top = c.score !== null && c.score >= r.score && r.score > 0;
            return (
              <div key={c.line} className={cn("flex px-3", top ? "bg-rose-500/15" : c.score !== null ? "bg-amber-500/[0.06]" : "opacity-60")}>
                <span className="mr-3 w-8 shrink-0 select-none text-right text-muted-foreground">{c.line}</span>
                <span className="whitespace-pre">{c.text || " "}</span>
                {c.score !== null && <span className="ml-auto pl-4 text-[10px] text-muted-foreground tabular-nums">{c.score.toFixed(2)}</span>}
              </div>
            );
          })}
        </pre>
      )}
    </div>
  );
}

export function BugRegionCard({ job }: { job: JobDetail }) {
  const loc = job.localization;
  const [openRank, setOpenRank] = useState<number | null>(1);
  if (!loc) return null;
  const ctxCut = loc.context_chars_full && loc.context_chars_focused !== undefined && loc.context_chars_full > 0
    ? Math.max(0, Math.round(100 * (1 - loc.context_chars_focused / loc.context_chars_full))) : null;
  return (
    <Card className="border-rose-500/30">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2"><Crosshair className="h-4 w-4 text-rose-400" />{tx("Bug Region Isolation")}</CardTitle>
          <div className="flex gap-2"><Badge tone="neutral">SBFL · {loc.formula}</Badge><Badge tone="success">{tx("Own algorithm · no AI")}</Badge></div>
        </div>
        <CardDescription>{tx("Every test was run inside the Error Twin while recording which lines it executed. Lines run mostly by failing tests are scored as suspicious, and the code is split into blocks so only the buggy part is handed to the fixer.")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        {loc.status !== "ok" ? (
          <p className="text-muted-foreground">{loc.message}</p>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2 text-xs md:grid-cols-4">
              {[[tx("Failing tests traced"), String(loc.failing_tests)], [tx("Passing tests traced"), String(loc.passing_tests)],
                [tx("Code set aside"), `${loc.reduction_pct}%`], [tx("AI context reduced"), ctxCut === null ? "-" : `${ctxCut}%`]].map(([k, v]) => (
                <div key={k} className="rounded-lg bg-muted/40 p-2"><p className="text-muted-foreground">{k}</p><p className="text-base font-semibold tabular-nums">{v}</p></div>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">
              {tx("Isolated")} <b className="text-foreground">{loc.isolated_lines}</b> {tx("of")} <b className="text-foreground">{loc.app_lines_total}</b> {tx("application lines in")} {loc.duration_ms} ms.
            </p>
            <div className="space-y-2">
              {loc.regions.map((r) => <RegionView key={r.rank} r={r} open={openRank === r.rank} onToggle={() => setOpenRank(openRank === r.rank ? null : r.rank)} />)}
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}

export function TwinCard({ job }: { job: JobDetail }) {
  const t = job.twin;
  if (!t) return null;
  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle className="flex items-center gap-2"><Boxes className="h-4 w-4 text-violet-400" />{tx("Error Twin ")}{t.twin_id}</CardTitle>
          <Badge tone={t.status === "destroyed" ? "neutral" : t.status === "ready" ? "processing" : "warning"} pulse={t.status === "ready"}>{t.status}</Badge>
        </div>
        <CardDescription>{t.runner === "docker" ? "Docker container isolation" : "Restricted local sandbox (bundled demo projects only)"}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <div className="grid grid-cols-2 gap-2 text-xs md:grid-cols-4">
          {[["Network", t.network], ["CPU", t.cpu_limit], ["Memory", t.memory_limit], ["Timeout", `${t.timeout_seconds}s`], ["Files copied", String(t.files_copied)],
            ["Excluded", String(t.files_excluded.length)], ["Created", formatDate(t.created_at)], ["Destroyed", t.destroyed_at ? formatDate(t.destroyed_at) : "-"]].map(([k, v]) => (
            <div key={k} className="rounded-lg bg-muted/40 p-2"><p className="text-muted-foreground">{k}</p><p className="truncate font-medium">{v}</p></div>
          ))}
        </div>
        {t.mocks.length > 0 && (
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">{tx("External dependencies replaced")}</p>
            <div className="space-y-1.5">
              {t.mocks.map((m) => (
                <div key={m.dependency} className="flex flex-wrap items-center gap-2 rounded-md border p-2 text-xs">
                  <code className="font-mono font-semibold">{m.dependency}</code><span className="text-muted-foreground">{m.kind}</span>
                  <ArrowRight className="h-3 w-3" /><span className="text-emerald-600 dark:text-emerald-300">{m.replacement}</span>
                </div>
              ))}
            </div>
          </div>
        )}
        <div>
          <p className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">{tx("Synthetic environment (keys only)")}</p>
          <div className="flex flex-wrap gap-1">{t.synthetic_env_keys.map((k) => <span key={k} className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px]">{k}</span>)}</div>
        </div>
        {t.files_excluded.length > 0 && <p className="text-xs text-muted-foreground"><Lock className="mr-1 inline h-3 w-3" />{tx("Kept out of the twin: ")}{t.files_excluded.slice(0, 6).join(", ")}</p>}
        {t.deletion_record?.signature && (
          <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/5 p-3 text-xs">
            <p className="flex items-center gap-1.5 font-medium text-emerald-600 dark:text-emerald-300"><ShieldCheck className="h-3.5 w-3.5" />{tx("Signed deletion record")}</p>
            <p className="mt-1 text-muted-foreground">{t.deletion_record.files_removed ?? "-"}{tx(" files removed · workspace removed: ")}{String(t.deletion_record.workspace_removed)}</p>
            <code className="mt-1 block truncate font-mono text-[10.5px] text-muted-foreground">{t.deletion_record.signature}</code>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export function ChangesPanel({ job }: { job: JobDetail }) {
  if (!job.code_changes.length) return <p className="text-sm text-muted-foreground">{tx("No code changes were produced.")}</p>;
  return (
    <div className="space-y-4">
      {job.code_changes.map((c) => <DiffViewer key={c.file_path} path={c.file_path} diff={c.diff} />)}
    </div>
  );
}

function outcomeBadge(o: string | undefined) {
  if (!o) return <Badge>{tx("not run")}</Badge>;
  return <Badge tone={o === "passed" ? "success" : o === "failed" || o === "error" ? "danger" : "neutral"} className="capitalize">{o}</Badge>;
}

export function TestsPanel({ job }: { job: JobDetail }) {
  const get = (phase: string, suite: string) => job.test_results.filter((t) => t.phase === phase && t.suite === suite).slice(-1)[0];
  const rows: [string, TestRun | undefined, TestRun | undefined][] = [
    ["Reproduction test", get("before", "reproduction"), get("after", "reproduction")],
    ["Regression suite", get("before", "regression"), get("after", "regression")],
  ];
  const [log, setLog] = useState<TestRun | null>(null);
  return (
    <div className="space-y-4">
      <div className="overflow-hidden rounded-lg border">
        <table className="w-full text-sm">
          <thead className="bg-muted/40 text-left text-xs uppercase tracking-wider text-muted-foreground">
            <tr><th className="p-3">{tx("Suite")}</th><th className="p-3">{tx("Before fix")}</th><th className="p-3">{tx("After fix")}</th></tr>
          </thead>
          <tbody>
            {rows.map(([name, b, a]) => (
              <tr key={name} className="border-t">
                <td className="p-3 font-medium">{name}</td>
                {[b, a].map((r, i) => (
                  <td key={i} className="p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      {outcomeBadge(r?.outcome)}
                      {r && <span className="text-xs text-muted-foreground">{r.passed}/{r.total}{tx(" passed · ")}{formatDuration(r.duration_seconds)}</span>}
                      {r && <button onClick={() => setLog(r)} className="text-xs text-primary hover:underline">{tx("log")}</button>}
                    </div>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {job.test_results.filter((t) => t.phase === "after").map((r) => (
        <div key={r.id}>
          <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">{r.suite}{tx(" · after fix")}</p>
          <div className="grid gap-1.5 sm:grid-cols-2">
            {r.tests.map((t, i) => (
              <motion.div key={t.classname + t.name} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.03 }}
                className="flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-xs">
                {t.outcome === "passed" ? <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-500" /> : <XCircle className="h-3.5 w-3.5 shrink-0 text-rose-500" />}
                <span className="truncate font-mono">{t.name}</span><span className="ml-auto text-muted-foreground">{(t.time * 1000).toFixed(0)}{tx("ms")}</span>
              </motion.div>
            ))}
          </div>
        </div>
      ))}
      {log && <CodeBlock code={log.log || "(no output)"} title={`${log.suite} · ${log.phase} fix · exit code ${log.exit_code}`} maxHeight={420} />}
    </div>
  );
}

export function ReportCard({ job }: { job: JobDetail }) {
  const r = job.report;
  if (!r) return <p className="text-sm text-muted-foreground">{tx("No verification report. A report is produced only after the fix has been tested.")}</p>;
  const ok = r.status === "VERIFIED";
  return (
    <Card className={ok ? "border-emerald-500/30" : "border-rose-500/30"}>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2">{ok ? <BadgeCheck className="h-5 w-5 text-emerald-500" /> : <XCircle className="h-5 w-5 text-rose-500" />}{tx("Verification report")}</CardTitle>
          <Badge tone={ok ? "success" : "danger"}>{r.status}</Badge>
        </div>
        <CardDescription>{r.summary}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-1.5">
          {r.checks.map((c, i) => (
            <motion.div key={c.name} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.07 }} className="flex items-start gap-2 text-sm">
              {c.info ? <Info className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" /> : c.passed ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-500" />}
              <span>{c.name}{c.detail ? <span className="text-muted-foreground"> · {c.detail}</span> : null}</span>
            </motion.div>
          ))}
        </div>
        <div className="grid gap-2 text-xs md:grid-cols-3">
          <div className="rounded-lg bg-muted/40 p-2"><p className="text-muted-foreground">{tx("Modified files")}</p><p className="font-mono">{r.modified_files.join(", ")}</p></div>
          <div className="rounded-lg bg-muted/40 p-2"><p className="text-muted-foreground"><Clock className="mr-1 inline h-3 w-3" />{tx("Verified at")}</p><p>{formatDate(r.created_at)}</p></div>
          <div className="rounded-lg bg-muted/40 p-2"><p className="text-muted-foreground">{tx("Signature (HMAC-SHA256)")}</p><p className="truncate font-mono">{r.signature}</p></div>
        </div>
        <CodeBlock code={r.reproduction_test} title="Reproduction test" maxHeight={300} />
      </CardContent>
    </Card>
  );
}

export function SecurityWarnings({ job }: { job: JobDetail }) {
  return (
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><ShieldCheck className="h-4 w-4 text-emerald-400" />{tx("Security review of the patch")}</CardTitle></CardHeader>
      <CardContent>
        {job.security_warnings.length === 0 ? (
          <p className="flex items-center gap-2 text-sm text-emerald-600 dark:text-emerald-300"><CheckCircle2 className="h-4 w-4" />{tx("No secrets, dangerous calls or insecure configuration were added by this fix.")}</p>
        ) : job.security_warnings.map((w, i) => (
          <div key={i} className="mb-2 flex items-start gap-2 rounded-md border border-amber-500/30 p-2 text-sm"><AlertTriangle className="mt-0.5 h-4 w-4 text-amber-500" />
            <div><p className="font-medium">{w.title}</p><code className="text-xs text-muted-foreground">{w.file}: {w.detail}</code></div></div>
        ))}
      </CardContent>
    </Card>
  );
}

export function Timeline({ job }: { job: JobDetail }) {
  const dot = { success: "bg-emerald-500", warning: "bg-amber-500", error: "bg-rose-500", info: "bg-electric-500" } as Record<string, string>;
  return (
    <ol className="relative space-y-4 border-l pl-6">
      {job.events.map((e, i) => (
        <motion.li key={e.id} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: Math.min(i * 0.04, 0.6) }} className="relative">
          <span className={cn("absolute -left-[31px] top-1 h-3 w-3 rounded-full ring-4 ring-background", dot[e.level] ?? dot.info)} />
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground"><span className="font-mono">{e.stage}</span><span>{formatDate(e.created_at)}</span></div>
          <p className="mt-0.5 text-sm">{e.message}</p>
        </motion.li>
      ))}
    </ol>
  );
}

export function IssueCard({ job }: { job: JobDetail }) {
  const i = job.issue;
  if (!i) return null;
  return (
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><FileCode2 className="h-4 w-4" />{tx("Original issue")}</CardTitle><CardDescription>{i.title}</CardDescription></CardHeader>
      <CardContent className="space-y-3 text-sm">
        {i.description && <p className="leading-relaxed text-muted-foreground">{i.description}</p>}
        <div className="flex flex-wrap gap-1.5"><Badge className="capitalize">{i.category}</Badge><Badge className="capitalize">{i.severity}</Badge><Badge className="capitalize">{i.tier}{tx(" tier")}</Badge></div>
        {i.error_log && <CodeBlock code={i.error_log} title="Submitted error log (untrusted)" maxHeight={220} />}
        {i.attachments.length > 0 && <p className="text-xs text-muted-foreground">{tx("Attachments: ")}{i.attachments.map((a) => a.name).join(", ")}</p>}
      </CardContent>
    </Card>
  );
}

export { FlaskConical };

const PATTERN_LABEL: Record<string, string> = {
  shallow_copy: "Shallow copy", mutable_default: "Mutable default", wrong_key: "Wrong key", comparison: "Comparison",
  boolean: "Boolean operator", off_by_one: "Off-by-one", arithmetic: "Arithmetic", negation: "Inverted condition",
  constant: "Flag value", swap_args: "Argument order", wrong_variable: "Wrong variable",
};

export function RepairSearchCard({ job }: { job: JobDetail }) {
  const s = job.repair_search;
  const [all, setAll] = useState(false);
  if (!s) return null;
  const attempts = all ? s.attempts : s.attempts.slice(0, 8);
  return (
    <Card className="border-emerald-500/30">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2"><Wrench className="h-4 w-4 text-emerald-400" />{tx("Built-in repair engine")}</CardTitle>
          <div className="flex gap-2"><Badge tone="success">{tx("No AI · ₹0")}</Badge><Badge tone="neutral">{s.tried}/{s.generated} {tx("tested")} · {s.seconds}s</Badge></div>
        </div>
        <CardDescription>{tx("Known fix patterns were tried on the isolated bug region inside the Error Twin, most likely first. A candidate counts only if the failing test passes and every existing test still passes; among those, the one that changes the passing tests' behaviour least is chosen.")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {s.fix ? (
          <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/5 p-3">
            <p className="flex items-center gap-1.5 font-medium text-emerald-600 dark:text-emerald-300"><BadgeCheck className="h-4 w-4" />{s.fix.pattern_title}</p>
            <p className="mt-1 font-mono text-xs">{s.fix.file}:{s.fix.line} · {s.fix.function}()</p>
            <p className="mt-2 font-mono text-xs"><span className="rounded bg-rose-500/15 px-1 line-through">{s.fix.before}</span> <ArrowRight className="inline h-3 w-3" /> <span className="rounded bg-emerald-500/15 px-1">{s.fix.after}</span></p>
          </div>
        ) : (
          <p className="text-muted-foreground">{s.stopped}</p>
        )}
        {s.fix && s.confidence && (
          <div className={cn("rounded-lg border p-3 text-xs", s.confidence === "high" ? "border-emerald-500/25" : "border-amber-500/40 bg-amber-500/5")}>
            <p className="font-medium">{s.confidence === "high" ? tx("Confidence: high (the tests pin this fix down)") : tx("Confidence: low (suggested fix, not delivered)")}</p>
            {s.site_probes && <p className="mt-1 text-muted-foreground">{tx("Fix-site check:")} {s.site_probes.tested} {tx("other changes on the same line were tested;")} {s.site_probes.also_pass.length} {tx("also passed")}.</p>}
            {s.confidence_reasons?.map((r, i) => <p key={i} className="mt-1 text-amber-600 dark:text-amber-300">• {r}</p>)}
          </div>
        )}
        {s.alternatives?.length > 0 && (
          <div>
            <p className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">{tx("Other fixes that also passed (ranked lower)")}</p>
            {s.alternatives.map((a) => (
              <p key={a.n} className="font-mono text-[11px] text-muted-foreground">{a.file}:{a.line} <code>{a.before}</code> → <code>{a.after}</code>{a.behaviour_change !== undefined ? ` · Δ ${a.behaviour_change}` : ""}</p>
            ))}
          </div>
        )}
        <div>
          <p className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">{tx("Candidates tested")}</p>
          <div className="space-y-1">
            {attempts.map((a) => (
              <div key={a.n} className={cn("flex flex-wrap items-center gap-2 rounded-md border p-1.5 text-[11px]", a.chosen && "border-emerald-500/50")}>
                <span className="tabular-nums text-muted-foreground">#{a.n}</span><Badge tone="neutral">{PATTERN_LABEL[a.pattern] ?? a.pattern}</Badge>
                <span className="font-mono">{a.file}:{a.line}</span>
                <span className={cn("ml-auto", a.result?.startsWith("plausible") ? "text-emerald-600 dark:text-emerald-300" : "text-muted-foreground")}>{a.result}</span>
              </div>
            ))}
          </div>
          {s.attempts.length > 8 && <button type="button" className="mt-1 text-xs text-primary hover:underline" onClick={() => setAll(!all)}>{all ? tx("Show fewer") : `${tx("Show all")} ${s.attempts.length}`}</button>}
        </div>
      </CardContent>
    </Card>
  );
}

export function QualityCard({ job }: { job: JobDetail }) {
  const q = job.quality;
  if (!q) return null;
  const met = q.standards.filter((s) => s.met).length;
  return (
    <Card className="border-electric-500/30">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2"><ClipboardCheck className="h-4 w-4 text-electric-400" />{tx("Fix quality report")}</CardTitle>
          <div className="flex flex-wrap gap-2">
            <Badge tone={met === q.standards.length ? "success" : "warning"}>{met}/{q.standards.length} {tx("standard checks met")}</Badge>
            {q.cost_inr === 0 && <Badge tone="success">{tx("Fix cost ₹0")}</Badge>}
          </div>
        </div>
        <CardDescription>{tx("Evidence a reviewer needs to accept the fix, mapped to ISO/IEC 25010, ISO/IEC/IEEE 29119 and 14764, IEEE 1044 and PEP 8. \"Met\" means the evidence is present; it is not a certification.")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <Section title="Root cause">{q.root_cause}</Section>
        <div className="grid grid-cols-2 gap-2 text-xs md:grid-cols-4">
          {[[tx("Defect type (ODC)"), q.defect.odc_type], [tx("IEEE 1044 type"), q.defect.ieee1044_type],
            [tx("CWE"), q.defect.cwe ? q.defect.cwe.id : tx("none")], [tx("Change"), `${q.change.files.length} ${tx("file")} · +${q.change.lines_added}/-${q.change.lines_removed}`]].map(([k, v]) => (
            <div key={k} className="rounded-lg bg-muted/40 p-2"><p className="text-muted-foreground">{k}</p><p className="font-semibold">{v}</p></div>
          ))}
        </div>
        <div className="space-y-1.5">
          {q.standards.map((s, i) => (
            <div key={i} className="flex items-start gap-2 rounded-md border p-2 text-xs">
              {s.met ? <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-500" /> : <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-500" />}
              <div><p className="font-medium">{s.standard} · {s.characteristic}</p><p className="text-muted-foreground">{s.evidence}</p></div>
            </div>
          ))}
        </div>
        <div>
          <p className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">{tx("Reviewer checklist")}</p>
          {q.checklist.map((c, i) => (
            <p key={i} className="flex items-start gap-1.5 text-xs">
              {c.met === null ? <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-500" /> : c.met ? <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-500" /> : <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-500" />}{c.item}
            </p>
          ))}
        </div>
        <p className="text-xs text-muted-foreground">{tx("Static analysis:")} {q.static_analysis.ran ? q.static_analysis.tools.join(", ") : tx("not run")}
          {q.static_analysis.unavailable?.length ? ` · ${tx("not installed:")} ${q.static_analysis.unavailable.map((u) => u.tool).join(", ")}` : ""}</p>
        <CodeBlock title={tx("Commit message (Conventional Commits)")} code={q.commit_message} maxHeight={200} />
        <CodeBlock title={tx("Pull request description")} code={q.pr_description} maxHeight={260} />
        {q.regression_test && <CodeBlock title={tx("Regression test to keep in your suite")} code={q.regression_test} maxHeight={220} />}
      </CardContent>
    </Card>
  );
}
