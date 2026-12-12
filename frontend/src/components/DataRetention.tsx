import { t as tx } from "@/lib/i18n";
import { BadgeCheck, Download, FileLock2, KeyRound, ShieldOff, Timer, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Dialog, Select } from "@/components/ui";
import { api, download, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/utils";

export interface DeletionCertificate {
  number: string; project_name: string; reason: string; deleted_at: string | null; requested_by: string | null;
  key_destroyed: boolean; signature: string;
  items: { files_shredded?: number; bytes_shredded?: number; attachments?: number; jobs?: number; code_changes?: number;
    test_logs?: number; ai_analyses?: number; method?: string; kept?: string[] };
}

export interface RetentionInfo {
  policy: string; options: Record<string, string>; due_at: string | null; grace_minutes: number;
  certificate: DeletionCertificate | null;
}

const ORDER = ["keep", "after_delivery", "24h", "7d"];

export function DataRetentionCard({ projectId, retention, encrypted, deletedAt, isDemo, onChange }: {
  projectId: number; retention: RetentionInfo; encrypted: boolean; deletedAt: string | null; isDemo: boolean;
  onChange: () => void;
}) {
  const [saving, setSaving] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const cert = retention.certificate;

  const setPolicy = async (policy: string) => {
    setSaving(true);
    try {
      await api.patch(`/api/projects/${projectId}/retention`, { policy });
      toast.success(tx("Data retention updated"));
      onChange();
    } catch (e) { toast.error(errorMessage(e)); } finally { setSaving(false); }
  };
  const deleteNow = async () => {
    setDeleting(true);
    try {
      const r = await api.post<{ certificate: DeletionCertificate }>(`/api/projects/${projectId}/delete-data`);
      toast.success(tx("All project data deleted"), { description: `${tx("Certificate")} ${r.data.certificate.number}` });
      setConfirm(false);
      onChange();
    } catch (e) { toast.error(errorMessage(e)); } finally { setDeleting(false); }
  };

  if (deletedAt) {
    const it = cert?.items ?? {};
    return (
      <Card className="border-emerald-500/30">
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2"><BadgeCheck className="h-4 w-4 text-emerald-400" />{tx("Data deleted")}</CardTitle>
            {cert && <Badge tone="success">{cert.number}</Badge>}
          </div>
          <CardDescription>{tx("All code, logs, attachments and patches for this project were permanently erased on")} {formatDate(deletedAt)}.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          {cert && (
            <>
              <div className="grid grid-cols-2 gap-2 text-xs md:grid-cols-4">
                {[[tx("Files shredded"), String(it.files_shredded ?? 0)], [tx("Attachments"), String(it.attachments ?? 0)],
                  [tx("Jobs cleared"), String(it.jobs ?? 0)], [tx("Encryption key"), cert.key_destroyed ? tx("Destroyed") : "-"]].map(([k, v]) => (
                  <div key={k} className="rounded-lg bg-muted/40 p-2"><p className="text-muted-foreground">{k}</p><p className="font-semibold">{v}</p></div>
                ))}
              </div>
              <p className="text-xs text-muted-foreground">{tx("Kept for accounting (no code):")} {(it.kept ?? []).join(", ")}</p>
              <p className="break-all font-mono text-[10px] text-muted-foreground">HMAC-SHA256 {cert.signature}</p>
              <Button variant="outline" size="sm" onClick={() => download(`/api/projects/${projectId}/deletion-certificate.pdf`, `${cert.number}.pdf`)}>
                <Download className="h-4 w-4" />{tx("Download deletion certificate (PDF)")}
              </Button>
            </>
          )}
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2"><FileLock2 className="h-4 w-4 text-sky-400" />{tx("Data retention & privacy")}</CardTitle>
          {encrypted ? <Badge tone="success"><KeyRound className="h-3 w-3" />{tx("Encrypted at rest")}</Badge>
            : <Badge tone="neutral">{isDemo ? tx("Bundled demo code") : tx("No code stored")}</Badge>}
        </div>
        <CardDescription>{tx("Your code is stored only in encrypted form with its own key, and is decrypted just while a repair runs. Choose when we erase everything; you receive a signed deletion certificate.")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <div className="flex flex-col gap-2 md:flex-row md:items-center">
          <span className="text-muted-foreground">{tx("Delete my data")}</span>
          <Select className="md:w-96" value={retention.policy} disabled={saving} onChange={(e) => setPolicy(e.target.value)}>
            {ORDER.filter((k) => retention.options[k]).map((k) => <option key={k} value={k}>{tx(retention.options[k])}</option>)}
          </Select>
        </div>
        {retention.policy === "after_delivery" && (
          <p className="text-xs text-muted-foreground">{tx("Erased")} {retention.grace_minutes} {tx("minutes after a fix is approved and paid, so your download can finish.")}</p>
        )}
        {retention.due_at && (
          <p className="flex items-center gap-1.5 text-xs text-amber-500"><Timer className="h-3.5 w-3.5" />{tx("Scheduled deletion:")} {formatDate(retention.due_at)}</p>
        )}
        <Button variant="outline" className="border-rose-500/40 text-rose-500 hover:bg-rose-500/10" onClick={() => setConfirm(true)}>
          <ShieldOff className="h-4 w-4" />{tx("Delete all my data now")}
        </Button>
      </CardContent>
      <Dialog open={confirm} onClose={() => setConfirm(false)} title={tx("Delete all data for this project?")}
        description={tx("The code, attachments, logs, patches and test output are erased and the encryption key is destroyed. This cannot be undone. Job numbers, invoices and the signed pass/fail result are kept.")}>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirm(false)}>{tx("Cancel")}</Button>
          <Button variant="danger" loading={deleting} onClick={deleteNow}><Trash2 className="h-4 w-4" />{tx("Delete permanently")}</Button>
        </div>
      </Dialog>
    </Card>
  );
}
