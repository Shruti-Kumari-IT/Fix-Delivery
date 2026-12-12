import { t as tx } from "@/lib/i18n";
import { motion } from "framer-motion";
import { CheckCircle2, Clock, CreditCard, FileDown, Mail, QrCode, Receipt, Timer, Wallet, Zap } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { PageHeader } from "@/components/common";
import Subscriptions from "@/components/Subscriptions";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Dialog, EmptyState, ErrorState, Skeleton } from "@/components/ui";
import { download, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { formatMoney, payInvoice } from "@/lib/payments";
import type { Invoice, Pricing } from "@/lib/types";
import { formatDate } from "@/lib/utils";

const ICONS: Record<string, any> = { express: Zap, standard: Clock, planned: Timer };

export default function Billing() {
  const pricing = useApi<Pricing>("/api/billing/pricing");
  const [, setParams] = useSearchParams();
  const inv = useApi<{ payment_mode: string; currency: string; total_paid: number; total_due: number; invoices: Invoice[] }>("/api/billing/invoices");
  const [busy, setBusy] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<((v: boolean) => void) | null>(null);
  const nav = useNavigate();

  const pay = async (i: Invoice) => {
    setBusy(i.id);
    try {
      const r = await payInvoice(i, () => new Promise<boolean>((res) => setConfirm(() => res)));
      if (r) { toast.success(r.payment_mode === "test" ? "Test payment recorded" : "Payment successful"); nav("/app"); }
    } catch (e) { toast.error(errorMessage(e, "Payment failed")); } finally { setBusy(null); }
  };

  if (inv.error) return <ErrorState message={inv.error} onRetry={inv.reload} />;
  const p = pricing.data;
  return (
    <div>
      <PageHeader eyebrow="Billing" title="Pricing, invoices & payments"
        description="Pay per verified fix. You are only charged after a fix has been verified by tests and you have approved it." />

      {p?.payment_mode === "test" && (
        <div className="mb-5 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-700 dark:text-amber-300">
          <b>{tx("Test payment mode.")}</b>{tx(" Razorpay keys are not configured on this server, so payments are recorded as test payments and no money is charged. Add ")}<code>{tx("RAZORPAY_KEY_ID")}</code>{tx(" and ")}<code>{tx("RAZORPAY_KEY_SECRET")}</code>{tx(" to ")}<code>{tx(".env")}</code>{tx(" to accept real UPI, card and netbanking payments.")}
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-3">
        {pricing.loading || !p ? [1, 2, 3].map((i) => <Skeleton key={i} className="h-40" />) : p.tiers.map((t, i) => {
          const I = ICONS[t.tier] ?? Clock;
          return (
            <motion.div key={t.tier} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.07 }}>
              <Card className={t.tier === "express" ? "gradient-border p-5" : "p-5"}>
                <I className="h-5 w-5 text-electric-400" />
                <p className="mt-3 font-display text-lg font-bold capitalize">{t.tier}</p>
                <p className="text-sm text-muted-foreground">{tx("Delivered within ")}{t.hours < 48 ? `${t.hours} hours` : `${t.hours / 24} days`}{tx(" of reproduction")}</p>
                <p className="mt-3 font-display text-3xl font-extrabold">{formatMoney(t.price, p.currency)}<span className="text-sm font-medium text-muted-foreground">{tx(" / verified fix")}</span></p>
                <Button className="mt-4 w-full h-auto min-h-10 whitespace-normal py-2 text-center leading-snug" variant={t.tier === "express" ? "default" : "outline"} onClick={() => setParams({ plan: `fix_${t.tier}` })}>
                  <QrCode className="h-4 w-4 shrink-0" />{tx("Buy ")}{tx(t.tier[0].toUpperCase() + t.tier.slice(1))}{tx(" fix: scan UPI QR or pay online")}</Button>
                <Link to={`/app/issues/new?tier=${t.tier}`} className="mt-2 block text-center text-xs text-muted-foreground hover:text-primary">{tx("or report the issue first and pay after verification")}</Link>
              </Card>
            </motion.div>
          );
        })}
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><Wallet className="h-4 w-4" />{tx("Where and when do I pay?")}</CardTitle></CardHeader>
          <CardContent className="space-y-2 text-sm">
            {["Pay up front (Buy button above, UPI QR or Razorpay) or report an issue first. Triage, analysis and reproduction are free.",
              "When a fix is verified, review it on the approval page. Rejecting costs nothing.",
              "After you approve, an invoice is created. A prepaid fix pays it automatically; otherwise a Pay button appears on the job (and here).",
              "Pay securely with UPI, cards, netbanking or wallets through Razorpay Checkout.",
              "Once paid, the patched project ZIP, GitHub pull request and delivery are unlocked."].map((s, i) => (
              <div key={i} className="flex gap-2"><span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-electric-500/15 text-[11px] font-bold text-electric-400">{i + 1}</span>{tx(s)}</div>
            ))}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><CheckCircle2 className="h-4 w-4 text-emerald-400" />{tx("Guarantees")}</CardTitle></CardHeader>
          <CardContent className="space-y-2 text-sm">
            {(p?.rules ?? []).map((r) => <p key={r} className="flex gap-2"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />{tx(r)}</p>)}
            {p && <p className="flex gap-2 pt-2 text-muted-foreground"><Mail className="mt-0.5 h-4 w-4 shrink-0" />{tx("Billing questions: ")}{p.support.name}, <a className="text-primary hover:underline" href={`mailto:${p.support.email}`}>{p.support.email}</a></p>}
          </CardContent>
        </Card>
      </div>

      <Subscriptions />

      <Card className="mt-6">
        <CardHeader>
          <CardTitle className="flex items-center gap-2"><Receipt className="h-4 w-4" />{tx("Invoices")}</CardTitle>
          {inv.data && <CardDescription>{tx("Paid: ")}{formatMoney(inv.data.total_paid, inv.data.currency)}{tx(" · Outstanding: ")}{formatMoney(inv.data.total_due, inv.data.currency)}</CardDescription>}
        </CardHeader>
        <CardContent>
          {inv.loading ? <Skeleton className="h-24" /> : inv.data?.invoices.length === 0 ? (
            <EmptyState icon={CreditCard} title="No invoices yet" description="Invoices are created only when you approve a verified fix." action={<Link to="/app/approvals"><Button size="sm">{tx("Pending approvals")}</Button></Link>} />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs uppercase tracking-wider text-muted-foreground"><tr>{["Invoice", "Repair", "Tier", "Delivery", "Amount", "Status", ""].map((h) => <th key={h} className="p-2">{h}</th>)}</tr></thead>
                <tbody>
                  {inv.data?.invoices.map((i) => (
                    <tr key={i.id} className="border-t">
                      <td className="p-2 font-mono text-xs">{i.number}<div className="text-muted-foreground">{formatDate(i.created_at)}</div></td>
                      <td className="max-w-xs p-2"><Link to={`/app/jobs/${i.job_id}`} className="line-clamp-2 hover:text-primary">{i.title}</Link></td>
                      <td className="p-2 capitalize">{i.tier}</td>
                      <td className="p-2">{i.on_time ? <Badge tone="success">{tx("on time")}</Badge> : <Badge tone="warning">{tx("late · 50% off")}</Badge>}</td>
                      <td className="p-2 font-semibold">{formatMoney(i.amount_due, i.currency)}{(i.discount_amount > 0 || (i.coupon_discount ?? 0) > 0) && <div className="text-xs font-normal text-muted-foreground line-through">{formatMoney(i.list_amount, i.currency)}</div>}</td>
                      <td className="p-2">{i.status === "paid" ? <Badge tone="success">{i.payment_mode === "test" ? "paid (test)" : i.payment_mode === "prepaid" ? "paid (prepaid fix)" : i.payment_mode === "coupon" ? "paid (coupon)" : "paid"}</Badge> : i.status === "waived" ? <Badge>{tx("waived")}</Badge> : <Badge tone="warning">{tx("due")}</Badge>}</td>
                      <td className="p-2 text-right">{i.status === "pending" ? <Link to={`/app/jobs/${i.job_id}`}><Button size="sm">{tx("Pay ")}{formatMoney(i.amount_due, i.currency)}</Button></Link>
                        : <Button size="sm" variant="outline" onClick={() => download(`/api/billing/invoices/${i.id}/pdf`, `${i.number}.pdf`)}><FileDown className="h-3.5 w-3.5" />{tx("PDF")}</Button>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <Dialog open={!!confirm} onClose={() => { confirm?.(false); setConfirm(null); }} title="Test payment mode"
        description="Real payments are not configured, so no money will be charged. This records a test payment so you can try the complete flow.">
        <div className="flex justify-end gap-2"><Button variant="ghost" onClick={() => { confirm?.(false); setConfirm(null); }}>{tx("Cancel")}</Button>
          <Button onClick={() => { confirm?.(true); setConfirm(null); }}>{tx("Record test payment")}</Button></div>
      </Dialog>
    </div>
  );
}
