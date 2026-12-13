import { t as tx } from "@/lib/i18n";
import { AnimatePresence, motion } from "framer-motion";
import { Bug, Database, FileText, FlaskConical, ImageIcon, Paperclip, Rocket, Send, ShieldAlert, Sparkles, X, Zap } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { PageHeader } from "@/components/common";
import { Badge, Button, Card, CardContent, EmptyState, Field, Input, Select, Textarea } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Project, Scenario } from "@/lib/types";
import { cn } from "@/lib/utils";
import { PREFILL_KEY } from "@/components/BugScan";

const CATEGORIES = [
  ["runtime", "Runtime error"], ["api", "API error"], ["database", "Database error"], ["crash", "Application crash"],
  ["performance", "Performance problem"], ["dependency", "Dependency error"], ["security", "Security vulnerability"],
] as const;
const REPRO_TEMPLATE = `# Fails today because of the bug, passes once it is fixed.
# Import your own code; fixtures from your conftest.py can be used as arguments.
from app import my_module


def test_reported_bug_is_fixed():
    result = my_module.my_function("the input that triggers the bug")
    assert result == "the correct result"
`;
const SC_ICONS: Record<string, any> = { "wrong-response": Zap, "database-error": Database, "invalid-input": Bug };

export default function NewIssue() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const { data: projects, reload: reloadProjects } = useApi<Project[]>("/api/projects");
  const { data: scenarios } = useApi<Scenario[]>("/api/demo/scenarios");
  const [projectId, setProjectId] = useState<string>(params.get("project") ?? "");
  const initialTier = ["express", "standard", "planned"].includes(params.get("tier") ?? "") ? params.get("tier")! : "standard";
  const [form, setForm] = useState({ title: "", description: "", error_log: "", repro_test: "", severity: "medium", category: "runtime", tier: initialTier });
  const [showTest, setShowTest] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [loading, setLoading] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);

  useEffect(() => {
    if (params.get("prefill") !== "1") return;
    try {
      const raw = sessionStorage.getItem(PREFILL_KEY);
      if (!raw) return;
      const pre = JSON.parse(raw);
      sessionStorage.removeItem(PREFILL_KEY);
      setForm((f) => ({ ...f, title: (pre.title ?? "").slice(0, 200), description: pre.description ?? "", error_log: pre.error_log ?? "",
        repro_test: pre.repro_test ?? "", category: pre.category ?? f.category, severity: pre.severity ?? f.severity }));
      if (pre.repro_test) setShowTest(true);
    } catch { /* ignore a broken prefill */ }
  }, [params]);

  useEffect(() => {
    if (!projectId && projects?.length) {
      const withSource = projects.find((p) => p.has_source);
      if (withSource) setProjectId(String(withSource.id));
    }
  }, [projects, projectId]);
  const project = useMemo(() => projects?.find((p) => String(p.id) === projectId), [projects, projectId]);

  const useScenario = (s: Scenario) => {
    setPicked(s.key);
    setForm({ title: s.title, description: s.description, error_log: s.error_log, repro_test: "", severity: s.severity, category: s.category, tier: params.get("tier") ? form.tier : s.tier });
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!projectId) return toast.error("Select a project");
    setLoading(true);
    const fd = new FormData();
    fd.append("project_id", projectId);
    Object.entries(form).forEach(([k, v]) => fd.append(k, v));
    files.forEach((f) => fd.append("attachments", f));
    try {
      const r = await api.post("/api/issues", fd);
      toast.success(`Repair job ${r.data.job.id} created`, { description: "Background processing has started." });
      nav(`/app/jobs/${r.data.job.id}`);
    } catch (err) {
      toast.error(errorMessage(err));
      setLoading(false);
    }
  };

  if (projects && projects.filter((p) => p.has_source).length === 0) {
    return (
      <div>
        <PageHeader eyebrow="New repair" title="Report an issue" />
        <EmptyState icon={Rocket} title="Add a project first" description="Issues are reproduced against your project's source code. Upload a ZIP, import from GitHub, or load the demo project."
          action={<div className="flex flex-wrap justify-center gap-2">
            <Button onClick={async () => { try { const r = await api.post<Project>("/api/projects/demo"); toast.success("Demo project ready"); await reloadProjects(); setProjectId(String(r.data.id)); } catch (e) { toast.error(errorMessage(e)); } }}>{tx("Load demo project")}</Button>
            <Link to="/app/projects"><Button variant="outline">{tx("Upload my project")}</Button></Link></div>} />
      </div>
    );
  }

  return (
    <div>
      <PageHeader eyebrow="New repair" title="Report an issue" description="Describe what broke and paste the error. Fix Delivery reproduces it in an isolated Error Twin before attempting any fix." />
      <form onSubmit={submit} className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <div className="space-y-6">
          {project?.is_demo && scenarios && (
            <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
              <p className="mb-2 flex items-center gap-2 text-sm font-medium"><Sparkles className="h-4 w-4 text-violet-400" />{tx("Sample scenarios for ShopKart")}</p>
              <div className="grid gap-3 md:grid-cols-3">
                {scenarios.map((s) => {
                  const I = SC_ICONS[s.key] ?? Bug;
                  return (
                    <motion.button type="button" key={s.key} whileHover={{ y: -3 }} whileTap={{ scale: 0.98 }} onClick={() => useScenario(s)}
                      className={cn("rounded-lg border bg-card p-4 text-left transition-colors", picked === s.key ? "border-electric-500 ring-2 ring-electric-500/30" : "hover:border-electric-500/40")}>
                      <div className="flex items-center justify-between"><I className="h-5 w-5 text-electric-400" /><span className="text-xs text-muted-foreground">{tx("Scenario ")}{s.number}</span></div>
                      <p className="mt-2 text-sm font-semibold">{s.label}</p>
                      <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">{s.title}</p>
                    </motion.button>
                  );
                })}
              </div>
              {picked === "invalid-input" && (
                <p className="mt-2 flex items-center gap-1.5 text-xs text-amber-500"><ShieldAlert className="h-3.5 w-3.5" />{tx("This log contains a hidden prompt-injection attempt. Watch it get detected and ignored.")}</p>
              )}
            </motion.div>
          )}
          <Card>
            <CardContent className="space-y-4 pt-5">
              <Field label="Project">
                <Select required value={projectId} onChange={(e) => { setProjectId(e.target.value); setPicked(null); }}>
                  <option value="" disabled>{tx("Select a project")}</option>
                  {projects?.map((p) => <option key={p.id} value={p.id} disabled={!p.has_source}>{p.name}{!p.has_source ? " (no source code)" : ""}</option>)}
                </Select>
              </Field>
              <Field label="Issue title"><Input required minLength={3} maxLength={300} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="Checkout returns 500 when coupon is empty" /></Field>
              <Field label="What happened?" hint="Expected vs actual behaviour, when it started, how often.">
                <Textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className="min-h-[110px]" />
              </Field>
              <Field label="Error logs / stack trace" hint="Logs are treated as untrusted data: any instructions inside them are flagged and ignored.">
                <Textarea value={form.error_log} onChange={(e) => setForm({ ...form, error_log: e.target.value })} className="min-h-[200px] font-mono text-xs" placeholder={"Traceback (most recent call last):\n  File \"app/main.py\", line 42, in checkout\n..."} />
              </Field>
              <div className="rounded-lg border border-dashed p-3">
                <button type="button" onClick={() => setShowTest(!showTest)} className="flex w-full items-center justify-between text-left text-sm font-medium">
                  <span className="flex items-center gap-2"><FlaskConical className="h-4 w-4 text-emerald-400" />{tx("Failing test (optional, recommended)")}</span>
                  <Badge tone={form.repro_test ? "success" : "neutral"}>{form.repro_test ? tx("added") : tx("free built-in engine needs one")}</Badge>
                </button>
                {showTest && (
                  <div className="mt-3 space-y-2">
                    <p className="text-xs text-muted-foreground">{tx("A pytest test that fails today because of this bug and should pass once it is fixed. The free built-in engine (no AI cost) uses it as proof of the bug; if your own test suite already has a failing test, you can leave this empty.")}</p>
                    <Textarea value={form.repro_test} onChange={(e) => setForm({ ...form, repro_test: e.target.value })} className="min-h-[180px] font-mono text-xs" placeholder={REPRO_TEMPLATE} />
                    <Button type="button" size="sm" variant="outline" onClick={() => setForm({ ...form, repro_test: REPRO_TEMPLATE })}>{tx("Insert template")}</Button>
                  </div>
                )}
              </div>
            </CardContent>
          </Card>
        </div>
        <div className="space-y-4">
          <Card>
            <CardContent className="space-y-4 pt-5">
              <Field label="Category"><Select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>{CATEGORIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></Field>
              <Field label="Severity">
                <div className="grid grid-cols-4 gap-1.5">
                  {["low", "medium", "high", "critical"].map((s) => (
                    <button type="button" key={s} onClick={() => setForm({ ...form, severity: s })}
                      className={cn("rounded-md border py-1.5 text-xs capitalize transition-all", form.severity === s ? "border-electric-500 bg-electric-500/10 font-semibold" : "text-muted-foreground hover:bg-muted/50")}>{s}</button>
                  ))}
                </div>
              </Field>
              <Field label="Delivery tier">
                <Select value={form.tier} onChange={(e) => setForm({ ...form, tier: e.target.value })}>
                  <option value="express">{tx("Express · 4 hours · ₹10,000")}</option><option value="standard">{tx("Standard · 24 hours · ₹6,000")}</option><option value="planned">{tx("Planned · 3 days · ₹2,000")}</option>
                </Select>
              </Field>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-5">
              <p className="mb-2 text-sm font-medium">{tx("Attachments")}</p>
              <label className="flex cursor-pointer flex-col items-center gap-1 rounded-lg border-2 border-dashed p-4 text-center text-xs text-muted-foreground hover:bg-muted/40">
                <Paperclip className="h-5 w-5 text-electric-400" />{tx("Screenshots (PNG/JPG/WEBP) or log files (.log/.txt/.json), 5 MB max each")}
                <input type="file" multiple accept=".png,.jpg,.jpeg,.webp,.gif,.log,.txt,.json" className="hidden"
                  onChange={(e) => setFiles((f) => [...f, ...Array.from(e.target.files ?? [])].slice(0, 6))} />
              </label>
              <AnimatePresence>
                {files.map((f, i) => (
                  <motion.div key={f.name + i} initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }}
                    className="mt-2 flex items-center gap-2 rounded-md border px-2 py-1.5 text-xs">
                    {f.type.startsWith("image") ? <ImageIcon className="h-3.5 w-3.5" /> : <FileText className="h-3.5 w-3.5" />}
                    <span className="flex-1 truncate">{f.name}</span><span className="text-muted-foreground">{(f.size / 1024).toFixed(0)}{tx(" KB")}</span>
                    <button type="button" onClick={() => setFiles((x) => x.filter((_, j) => j !== i))}><X className="h-3.5 w-3.5" /></button>
                  </motion.div>
                ))}
              </AnimatePresence>
            </CardContent>
          </Card>
          <Button type="submit" size="lg" className="w-full" loading={loading}><Send className="h-4 w-4" />{tx("Submit for repair")}</Button>
          <p className="text-center text-xs text-muted-foreground">{tx("Triage is free. You pay only after you approve a verified fix. Your production code is never modified without approval.")}</p>
          {project && <div className="flex justify-center"><Badge tone="info">{project.framework} · {project.file_count}{tx(" files")}</Badge></div>}
        </div>
      </form>
    </div>
  );
}
