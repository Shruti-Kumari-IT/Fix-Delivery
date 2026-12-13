import { t as tx } from "@/lib/i18n";
import { Bot, Boxes, Github, KeyRound, Mail, MessageSquareText, Server, User } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";
import { PageHeader } from "@/components/common";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, Switch } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import type { SystemInfo } from "@/lib/types";
import { formatDate } from "@/lib/utils";

export default function Settings() {
  const { user, refresh } = useAuth();
  const [profile, setProfile] = useState({ full_name: user?.full_name ?? "", company: user?.company ?? "" });
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [token, setToken] = useState("");
  const [alerts, setAlerts] = useState({ phone: user?.phone ?? "", notify_sms: !!user?.notify_sms, notify_whatsapp: !!user?.notify_whatsapp });
  const [cmbKey, setCmbKey] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const gh = useApi<{ connected: boolean; username: string | null; scopes: string | null; connected_at: string | null }>("/api/github/status");
  const sys = useApi<SystemInfo>("/api/system/info");

  const wrap = (key: string, fn: () => Promise<void>) => async (e?: FormEvent) => {
    e?.preventDefault();
    setBusy(key);
    try { await fn(); } catch (err) { toast.error(errorMessage(err)); } finally { setBusy(null); }
  };

  return (
    <div>
      <PageHeader eyebrow="Account" title="Settings" description="Profile, security, integrations and platform status." />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><User className="h-4 w-4" />{tx("Profile")}</CardTitle><CardDescription>{user?.email} · {user?.role}{tx(" · member since ")}{formatDate(user?.created_at)}</CardDescription></CardHeader>
          <CardContent>
            <form className="space-y-4" onSubmit={wrap("profile", async () => { await api.patch("/api/auth/me", profile); await refresh(); toast.success("Profile updated"); })}>
              <Field label="Full name"><Input value={profile.full_name} onChange={(e) => setProfile({ ...profile, full_name: e.target.value })} /></Field>
              <Field label="Company"><Input value={profile.company} onChange={(e) => setProfile({ ...profile, company: e.target.value })} /></Field>
              <Button type="submit" loading={busy === "profile"}>{tx("Save profile")}</Button>
            </form>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><MessageSquareText className="h-4 w-4" />{tx("SMS & WhatsApp alerts")}</CardTitle>
            <CardDescription>{tx("Get a message on your phone when a verified fix is ready for approval, needs review, or a security patch is ready.")}</CardDescription></CardHeader>
          <CardContent>
            <form className="space-y-4" onSubmit={wrap("alerts", async () => {
              await api.patch("/api/auth/me", { full_name: user?.full_name ?? "", company: user?.company ?? "", ...alerts,
                ...(cmbKey.trim() ? { callmebot_apikey: cmbKey.trim() } : {}) });
              setCmbKey("");
              await refresh(); toast.success("Alert settings saved");
            })}>
              <Field label="Mobile number" hint="10-digit Indian number or with country code, e.g. +919876543210">
                <Input type="tel" inputMode="tel" value={alerts.phone} onChange={(e) => setAlerts({ ...alerts, phone: e.target.value })} placeholder="9876543210" />
              </Field>
              <div className="flex flex-wrap gap-6 text-sm">
                <label className="flex items-center gap-2"><Switch checked={alerts.notify_sms} onChange={(v) => setAlerts({ ...alerts, notify_sms: v })} />{tx("SMS")}</label>
                <label className="flex items-center gap-2"><Switch checked={alerts.notify_whatsapp} onChange={(v) => setAlerts({ ...alerts, notify_whatsapp: v })} />{tx("WhatsApp")}</label>
              </div>
              {alerts.notify_whatsapp && !sys.data?.messaging?.whatsapp && (
                <div className="space-y-2 rounded-md border border-emerald-500/30 bg-emerald-500/5 p-3 text-xs">
                  <p className="font-medium">{tx("Free WhatsApp alerts (CallMeBot) — one-time setup:")}</p>
                  <ol className="list-decimal space-y-0.5 pl-4 text-muted-foreground">
                    <li>{tx("Save +34 644 66 32 62 in your phone contacts.")}</li>
                    <li>{tx("From the WhatsApp of the number above, send it: I allow callmebot to send me messages")}</li>
                    <li>{tx("It replies with your API key. Paste it below, press Save alerts, then Send test message.")}</li>
                  </ol>
                  <Input value={cmbKey} onChange={(e) => setCmbKey(e.target.value)} placeholder={user?.whatsapp_free_ready ? tx("API key saved (enter a new one to replace it)") : tx("CallMeBot API key, e.g. 1234567")} />
                  {user?.whatsapp_free_ready && <p className="text-emerald-600 dark:text-emerald-300">{tx("WhatsApp is ready: alerts will be sent to your number.")}</p>}
                </div>
              )}
              {alerts.notify_sms && !sys.data?.messaging?.sms && (
                <p className="rounded-md border border-amber-500/30 bg-amber-500/10 p-2 text-xs text-amber-600 dark:text-amber-300">{tx("SMS needs a paid SMS provider (Twilio) on the server; until it is set up, SMS alerts are saved in the server log. Use WhatsApp for free alerts.")}</p>
              )}
              <div className="flex flex-wrap gap-2">
                <Button type="submit" loading={busy === "alerts"}>{tx("Save alerts")}</Button>
                <Button type="button" variant="outline" loading={busy === "test"} disabled={!user?.phone || !(user?.notify_sms || user?.notify_whatsapp)}
                  onClick={wrap("test", async () => {
                    const r = (await api.post("/api/auth/test-message")).data as Record<string, string>;
                    const txt = Object.entries(r).map(([k, v]) => `${k === "sms" ? "SMS" : "WhatsApp"}: ${v === "sent" ? "sent" : v === "saved" ? "saved to server log" : v}`).join(" · ");
                    (Object.values(r).some((v) => v.startsWith("failed")) ? toast.error : toast.success)(txt);
                  })}>{tx("Send test message")}</Button>
              </div>
            </form>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><KeyRound className="h-4 w-4" />{tx("Password")}</CardTitle></CardHeader>
          <CardContent>
            <form className="space-y-4" onSubmit={wrap("pw", async () => { await api.post("/api/auth/change-password", pw); setPw({ current_password: "", new_password: "" }); toast.success("Password changed"); })}>
              <Field label="Current password"><Input type="password" required value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></Field>
              <Field label="New password" hint="At least 8 characters with letters and numbers"><Input type="password" required value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
              <Button type="submit" loading={busy === "pw"}>{tx("Change password")}</Button>
            </form>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Github className="h-4 w-4" />{tx("GitHub integration")}</CardTitle>
            <CardDescription>{tx("Use a fine-grained personal access token limited to the repositories you choose (Contents and Pull requests: read & write). We never ask for your GitHub password. Tokens are stored encrypted.")}</CardDescription>
          </CardHeader>
          <CardContent>
            {gh.data?.connected ? (
              <div className="space-y-3">
                <p className="text-sm">{tx("Connected as ")}<b>{gh.data.username}</b> <Badge tone="success">{tx("active")}</Badge></p>
                <p className="text-xs text-muted-foreground">{tx("Connected ")}{formatDate(gh.data.connected_at)}{tx(" · scopes: ")}{gh.data.scopes}</p>
                <Button variant="outline" loading={busy === "ghd"} onClick={wrap("ghd", async () => { await api.delete("/api/github/connect"); await gh.reload(); toast.success("GitHub disconnected"); })}>{tx("Disconnect")}</Button>
              </div>
            ) : (
              <form className="space-y-3" onSubmit={wrap("gh", async () => { await api.post("/api/github/connect", { token }); setToken(""); await gh.reload(); toast.success("GitHub connected"); })}>
                <Field label="Fine-grained token"><Input type="password" value={token} onChange={(e) => setToken(e.target.value)} placeholder="github_pat_..." /></Field>
                <Button type="submit" loading={busy === "gh"} disabled={token.length < 20}>{tx("Connect GitHub")}</Button>
                <p className="text-xs text-muted-foreground">{tx("No GitHub? The local workflow still works: download a verified .patch or the patched project ZIP after approval.")}</p>
              </form>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><Server className="h-4 w-4" />{tx("Platform status")}</CardTitle><CardDescription>{tx("What this installation is actually running with")}</CardDescription></CardHeader>
          <CardContent className="space-y-3 text-sm">
            {sys.data && (
              <>
                <div className="flex items-start gap-3"><Bot className="mt-0.5 h-4 w-4 text-electric-400" /><div>
                  <p className="font-medium">{tx("AI engine: ")}{sys.data.demo_mode ? "Built-in offline engine" : `Cloud AI (${sys.data.ai_model})`}</p>
                  <p className="text-xs text-muted-foreground">{sys.data.demo_mode ? "The built-in engine repairs the bundled demo scenarios offline. Add an AI API key in .env to analyse any Python project." : "Analyses, reproduction tests and fixes are generated by the cloud AI engine."}</p></div></div>
                <div className="flex items-start gap-3"><Boxes className="mt-0.5 h-4 w-4 text-violet-400" /><div>
                  <p className="font-medium">{tx("Error Twin runner: ")}{sys.data.twin_runner.docker_available && sys.data.twin_runner.twin_image_present ? "Docker" : "Local restricted sandbox"}</p>
                  <p className="text-xs text-muted-foreground">{tx("Docker daemon ")}{sys.data.twin_runner.docker_available ? "reachable" : "not reachable"}{tx(" · twin image ")}{sys.data.twin_runner.twin_image_present ? "present" : "missing"}. {!(sys.data.twin_runner.docker_available && sys.data.twin_runner.twin_image_present) && "Uploaded projects require Docker; demo projects run in the local sandbox."}</p></div></div>
                <div className="flex items-start gap-3"><Mail className="mt-0.5 h-4 w-4 text-emerald-400" /><div>
                  <p className="font-medium">{tx("Email: ")}{sys.data.email?.enabled ? "SMTP configured, emails are sent" : "Not configured (emails saved to backend/data/outbox)"}</p>
                  <p className="text-xs text-muted-foreground">{tx("Your address: ")}{user?.email} · {user?.email_verified ? "confirmed" : "not confirmed yet"}</p>
                  {user?.role === "admin" && <Button size="sm" variant="outline" className="mt-2" loading={busy === "mail"}
                    onClick={wrap("mail", async () => { await api.post("/api/admin/test-email"); toast.success(`Test email sent to ${user.email}`); })}>{tx("Send test email")}</Button>}
                </div></div>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  <Badge>{tx("queue: ")}{sys.data.task_backend}</Badge>
                  {Object.entries(sys.data.limits).map(([k, v]) => <Badge key={k}>{k.replace(/_/g, " ")}: {v}</Badge>)}
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
