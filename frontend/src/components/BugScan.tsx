import { t as tx } from "@/lib/i18n";
import { Bug, ChevronDown, FlaskConical, Loader2, ScanSearch, Wrench } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { CodeBlock } from "@/components/common";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, SeverityBadge } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { timeAgo, cn } from "@/lib/utils";

export interface BugFinding {
  id: number; source: string; rule: string; title: string; severity: string; category: string; file: string; line: number;
  code: string; message: string; fix_hint: string; confidence: number; fixable: boolean; traceback?: string; repro_test?: string;
  issue?: { title: string; description: string; error_log: string; repro_test: string; category: string; severity: string };
}
interface BugScanOut {
  id: number; status: "running" | "done" | "failed"; error: string; created_at: string; finished_at: string | null;
  findings: BugFinding[];
  summary: { phase?: string; counts?: Record<string, number>; total?: number; fixable?: number; files?: number; tools?: string[]; notes?: string[]; seconds?: number;
    runtime?: { runner: string | null; tests: { total: number; passed: number; failed: number; errors: number } | null; probe: { apps: { module: string; attr: string; kind: string }[]; requests: number } | null } };
}

export const PREFILL_KEY = "fd-issue-prefill";

const SOURCE_LABEL: Record<string, string> = { static: "Code analysis", security: "Security rule", tests: "Your tests", runtime: "Runtime check" };

export function BugScanCard({ projectId, hasSource }: { projectId: number; hasSource: boolean }) {
  const nav = useNavigate();
  const scan = useApi<BugScanOut | null>(`/api/security/projects/${projectId}/bugscan/latest`, { poll: (d) => (d?.status === "running" ? 3000 : false) });
  const [starting, setStarting] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [showAll, setShowAll] = useState(false);
  const s = scan.data;

  const start = async () => {
    setStarting(true);
    try {
      await api.post(`/api/security/projects/${projectId}/bugscan`);
      toast.success(tx("Bug scan started"), { description: tx("Usually 1–3 minutes. You can keep working.") });
      await scan.reload();
    } catch (e) { toast.error(errorMessage(e)); } finally { setStarting(false); }
  };

  const toIssue = (f: BugFinding) => {
    const issue = f.issue ?? {
      title: `${f.title} (${f.file}:${f.line})`, category: f.category === "security" ? "security" : "runtime",
      severity: f.severity === "critical" ? "critical" : f.severity === "high" ? "high" : "medium",
      error_log: f.traceback || "", repro_test: "",
      description: `Bug scan finding ${f.rule} in ${f.file} line ${f.line}:\n${f.message}\n\nSuggested fix: ${f.fix_hint}\n\nCode: ${f.code}`,
    };
    sessionStorage.setItem(PREFILL_KEY, JSON.stringify(issue));
    nav(`/app/issues/new?project=${projectId}&prefill=1`);
  };

  const running = s?.status === "running";
  const findings = s?.findings ?? [];
  const shown = showAll ? findings : findings.slice(0, 12);
  const c = s?.summary?.counts ?? {};

  return (
    <Card className="border-electric-500/30">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2"><ScanSearch className="h-4 w-4 text-electric-400" />{tx("Bug scan")}</CardTitle>
          <Button onClick={start} loading={starting} disabled={!hasSource || running}><Bug className="h-4 w-4" />{running ? tx("Scanning…") : s ? tx("Scan again") : tx("Find bugs")}</Button>
        </div>
        <CardDescription>{tx("Finds bugs without a bug report: reads every file for known bug patterns and security problems, runs your tests, imports every module and calls every API route with test inputs inside a sealed Error Twin. Crashes and failing tests can be fixed automatically.")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {!s && <p className="text-muted-foreground">{tx("No bug scan yet.")}</p>}
        {running && (
          <div className="space-y-1">
            <p className="flex items-center gap-2 text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" />{s?.summary?.phase ? tx(s.summary.phase) : tx("Scanning: code analysis, tests and runtime checks (usually 1–3 minutes)…")}</p>
            <p className="text-xs text-muted-foreground">{tx("The first scan of a project installs its packages in the sealed test copy; later scans reuse them and are about a minute faster.")}</p>
          </div>
        )}
        {s?.status === "failed" && <p className="text-rose-500">{tx("The scan failed:")} {s.error}</p>}
        {s?.status === "done" && (
          <>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <Badge tone={(s.summary.total ?? 0) ? "warning" : "success"}>{s.summary.total ?? 0} {tx("findings")}</Badge>
              {["critical", "high", "medium", "low"].map((k) => (c[k] ? <SeverityBadge key={k} severity={k} /> : null))}
              {(s.summary.fixable ?? 0) > 0 && <Badge tone="success"><Wrench className="mr-1 h-3 w-3" />{s.summary.fixable} {tx("auto-fixable")}</Badge>}
              <span className="text-muted-foreground">{s.summary.files} {tx("files")} · {s.summary.seconds}s · {timeAgo(s.finished_at ?? s.created_at)}</span>
            </div>
            <p className="text-xs text-muted-foreground">
              {tx("Checks:")} {(s.summary.tools ?? []).join(", ")}
              {s.summary.runtime?.tests ? ` · ${tx("tests")} ${s.summary.runtime.tests.passed}/${s.summary.runtime.tests.total} ${tx("pass")}` : ""}
              {s.summary.runtime?.probe ? ` · ${s.summary.runtime.probe.requests} ${tx("API calls tried")}` : ""}
            </p>
            {s.summary.notes?.map((n, i) => <p key={i} className="text-xs text-amber-600 dark:text-amber-300">{n}</p>)}
            {findings.length === 0 && <p className="text-emerald-600 dark:text-emerald-300">{tx("No bugs found by these checks. Bugs that only show with specific data still need a failing test: use Report issue.")}</p>}
            <div className="space-y-2">
              {shown.map((f) => (
                <div key={f.id} className={cn("rounded-lg border p-3", f.fixable && "border-emerald-500/40")}>
                  <button type="button" className="flex w-full flex-wrap items-center gap-2 text-left" onClick={() => setOpen(open === f.id ? null : f.id)}>
                    <SeverityBadge severity={f.severity} />
                    <span className="font-medium">{f.title}</span>
                    <span className="font-mono text-xs text-muted-foreground">{f.file}{f.line ? `:${f.line}` : ""}</span>
                    <Badge tone="neutral" className="ml-auto">{tx(SOURCE_LABEL[f.source] ?? f.source)}</Badge>
                    <ChevronDown className={cn("h-4 w-4 transition-transform", open === f.id && "rotate-180")} />
                  </button>
                  {open === f.id && (
                    <div className="mt-2 space-y-2 text-xs">
                      <p>{f.message}</p>
                      {f.code && <pre className="overflow-x-auto rounded bg-muted/50 p-2 font-mono">{f.code}</pre>}
                      <p className="text-muted-foreground"><span className="font-medium text-foreground">{tx("How to fix:")}</span> {f.fix_hint}</p>
                      {f.traceback && <CodeBlock title={tx("Traceback")} code={f.traceback} maxHeight={180} />}
                      {f.repro_test && <CodeBlock title={tx("Generated failing test")} code={f.repro_test} maxHeight={180} />}
                    </div>
                  )}
                  <div className="mt-2 flex gap-2">
                    {f.fixable
                      ? <Button size="sm" onClick={() => toIssue(f)}><Wrench className="h-3.5 w-3.5" />{tx("Fix automatically")}</Button>
                      : <Button size="sm" variant="outline" onClick={() => toIssue(f)}><FlaskConical className="h-3.5 w-3.5" />{tx("Report as issue")}</Button>}
                  </div>
                </div>
              ))}
            </div>
            {findings.length > 12 && <button type="button" className="text-xs text-primary hover:underline" onClick={() => setShowAll(!showAll)}>{showAll ? tx("Show fewer") : `${tx("Show all")} ${findings.length}`}</button>}
          </>
        )}
      </CardContent>
    </Card>
  );
}
