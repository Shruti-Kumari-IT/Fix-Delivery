import { t as tx } from "@/lib/i18n";
import { motion } from "framer-motion";
import { FileCode2, FolderGit2, Github, Plus, Sparkles, UploadCloud } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { fadeUp, PageHeader, stagger } from "@/components/common";
import { Tilt } from "@/components/Tilt";
import { Badge, Button, Card, Dialog, EmptyState, ErrorState, Field, Input, Select, Skeleton, Textarea } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Project } from "@/lib/types";
import { timeAgo } from "@/lib/utils";

export default function Projects() {
  const { data, error, loading, reload } = useApi<Project[]>("/api/projects");
  const [open, setOpen] = useState(false);
  const [creatingDemo, setCreatingDemo] = useState(false);
  const [params] = useSearchParams();
  const nav = useNavigate();

  const createDemo = async () => {
    setCreatingDemo(true);
    try {
      const r = await api.post<Project>("/api/projects/demo");
      toast.success("ShopKart demo project created", { description: "Three seeded bugs are ready to be repaired." });
      nav(`/app/projects/${r.data.id}`);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setCreatingDemo(false);
    }
  };

  return (
    <div>
      <PageHeader eyebrow="Workspace" title="Projects" description="Python services Fix Delivery can analyse, reproduce and repair. FastAPI and Flask are prioritised."
        actions={<><Button variant="outline" onClick={createDemo} loading={creatingDemo}><Sparkles className="h-4 w-4" />{tx("Load demo project")}</Button><Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" />{tx("New project")}</Button></>} />

      {params.get("welcome") && !loading && data?.length === 0 && (
        <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} className="gradient-border mb-6 rounded-xl bg-card p-5">
          <p className="font-display font-semibold">{tx("Welcome to Fix Delivery 👋")}</p>
          <p className="mt-1 text-sm text-muted-foreground">{tx("The fastest way to see the platform work: load the ShopKart demo, then report one of its three seeded bugs.")}</p>
          <Button className="mt-3" size="sm" onClick={createDemo} loading={creatingDemo}>{tx("Load ShopKart demo")}</Button>
        </motion.div>
      )}

      {error && <ErrorState message={error} onRetry={reload} />}
      {loading && <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-44" />)}</div>}
      {!loading && data?.length === 0 && (
        <EmptyState icon={FolderGit2} title="No projects yet" description="Create a project and upload a ZIP or connect GitHub, or load the demo project."
          action={<div className="flex gap-2"><Button variant="outline" onClick={createDemo} loading={creatingDemo}>{tx("Load demo")}</Button><Button onClick={() => setOpen(true)}>{tx("New project")}</Button></div>} />
      )}
      <motion.div variants={stagger} initial="hidden" animate="show" className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {data?.map((p) => (
          <motion.div key={p.id} variants={fadeUp}>
            <Link to={`/app/projects/${p.id}`}>
              <Tilt max={10} depth={22}><Card className="depth-shadow group h-full p-5">
                <div className="flex items-start justify-between">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-gradient-to-br from-electric-500/20 to-violet-600/20 text-electric-400 transition-transform group-hover:scale-110">
                    {p.source_type === "github" ? <Github className="h-5 w-5" /> : <FileCode2 className="h-5 w-5" />}
                  </div>
                  <div className="flex gap-1.5">
                    {p.is_demo && <Badge tone="violet">{tx("Demo")}</Badge>}
                    <Badge tone={p.has_source ? "success" : "warning"}>{p.has_source ? p.source_type : "no code"}</Badge>
                  </div>
                </div>
                <h3 className="mt-4 font-display text-lg font-semibold">{p.name}</h3>
                <p className="mt-1 line-clamp-2 text-sm text-muted-foreground">{p.description || "No description"}</p>
                <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                  <span className="capitalize">{p.language} · {p.framework}</span>
                  <span>{p.file_count}{tx(" files")}</span>
                  <span>{p.job_count ?? 0}{tx(" jobs")}</span>
                  <span>{timeAgo(p.created_at)}</span>
                </div>
              </Card></Tilt>
            </Link>
          </motion.div>
        ))}
      </motion.div>
      <NewProjectDialog open={open} onClose={() => setOpen(false)} onCreated={(id) => nav(`/app/projects/${id}`)} />
    </div>
  );
}

function NewProjectDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (id: number) => void }) {
  const [form, setForm] = useState({ name: "", description: "", framework: "unknown" });
  const [file, setFile] = useState<File | null>(null);
  const [repo, setRepo] = useState("");
  const [mode, setMode] = useState<"zip" | "github" | "later">("zip");
  const [loading, setLoading] = useState(false);
  const [drag, setDrag] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      const p = (await api.post<Project>("/api/projects", { ...form, language: "python" })).data;
      if (mode === "zip" && file) {
        const fd = new FormData();
        fd.append("file", file);
        const r = await api.post(`/api/projects/${p.id}/upload`, fd);
        const skipped = r.data.upload?.skipped?.length ?? 0;
        toast.success(`Uploaded ${r.data.upload?.extracted} files`, { description: skipped ? `${skipped} file(s) excluded for safety (secrets, symlinks, oversized).` : undefined });
      } else if (mode === "github" && repo) {
        await api.post(`/api/projects/${p.id}/github`, { repo });
        toast.success(`Imported ${repo}`);
      } else {
        toast.success("Project created");
      }
      onClose();
      onCreated(p.id);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };
  return (
    <Dialog open={open} onClose={onClose} title="New project" description="Only Python services are supported in this release." className="max-w-xl">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Project name"><Input required minLength={2} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="payments-api" /></Field>
        <Field label="Description"><Textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className="min-h-[70px]" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Language"><Select disabled value="python"><option value="python">{tx("Python")}</option></Select></Field>
          <Field label="Framework"><Select value={form.framework} onChange={(e) => setForm({ ...form, framework: e.target.value })}>
            <option value="unknown">{tx("Auto-detect")}</option><option value="fastapi">{tx("FastAPI")}</option><option value="flask">{tx("Flask")}</option><option value="django">{tx("Django")}</option><option value="python">{tx("Plain Python")}</option>
          </Select></Field>
        </div>
        <div className="grid grid-cols-3 gap-2">
          {([["zip", "Upload ZIP", UploadCloud], ["github", "GitHub", Github], ["later", "Add later", Plus]] as const).map(([m, l, I]) => (
            <button type="button" key={m} onClick={() => setMode(m)} className={`flex items-center justify-center gap-2 rounded-lg border p-2.5 text-sm transition-colors ${mode === m ? "border-electric-500 bg-electric-500/10 text-foreground" : "text-muted-foreground hover:bg-muted/50"}`}>
              <I className="h-4 w-4" />{l}
            </button>
          ))}
        </div>
        {mode === "zip" && (
          <label onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); const f = e.dataTransfer.files[0]; if (f) setFile(f); }}
            className={`flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed p-6 text-center transition-colors ${drag ? "border-electric-500 bg-electric-500/5" : "hover:bg-muted/40"}`}>
            <UploadCloud className="mb-2 h-7 w-7 text-electric-400" />
            <span className="text-sm">{file ? file.name : "Drop a .zip of your source code, or click to browse"}</span>
            <span className="mt-1 text-xs text-muted-foreground">{tx("Max 25 MB. .env files, keys and symlinks are excluded automatically.")}</span>
            <input type="file" accept=".zip" className="hidden" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </label>
        )}
        {mode === "github" && (
          <Field label="Repository" hint="owner/name. Connect GitHub first in Settings → Integrations.">
            <Input value={repo} onChange={(e) => setRepo(e.target.value)} placeholder="acme/payments-api" pattern="[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+" />
          </Field>
        )}
        <div className="flex justify-end gap-2 pt-2">
          <Button type="button" variant="ghost" onClick={onClose}>{tx("Cancel")}</Button>
          <Button type="submit" loading={loading} disabled={(mode === "zip" && !file) || (mode === "github" && !repo)}>{tx("Create project")}</Button>
        </div>
      </form>
    </Dialog>
  );
}
