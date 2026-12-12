import { t as tx } from "@/lib/i18n";
import { motion } from "framer-motion";
import { BadgeCheck, Clock, CreditCard, FileDown, ShieldCheck, Ticket, TimerOff } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { api, download, errorMessage } from "@/lib/api";
import { formatMoney, payInvoice } from "@/lib/payments";
import type { Invoice, JobDetail } from "@/lib/types";
import { formatDate } from "@/lib/utils";
import { Badge, Button, Card, CardContent, Dialog, Input } from "./ui";

export function DeliveryPromise({ job }: { job: JobDetail }) {
  const d = job.delivery;
  if (!d?.promised_by) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      <Clock className="h-3.5 w-3.5" /><span>{d.tier_label}{tx(": promised by ")}<b className="text-foreground">{formatDate(d.promised_by)}</b></span>
      {d.delivered_at && (d.on_time ? <Badge tone="success">{tx("delivered on time")}</Badge> : <Badge tone="warning"><TimerOff className="h-3 w-3" />{tx("late: 50% refunded")}</Badge>)}
    </div>
  );
}

export function PaymentCard({ job, onPaid }: { job: JobDetail; onPaid: () => void }) {
  const inv = job.invoice;
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<((v: boolean) => void) | null>(null);
  const nav = useNavigate();
  const [coupon, setCoupon] = useState("");
  const [applying, setApplying] = useState(false);
  if (!inv) return null;
  const applyCoupon = async () => {
    setApplying(true);
    try {
      const r = (await api.post(`/api/billing/invoices/${inv.id}/coupon`, { code: coupon })).data;
      toast.success(`Coupon ${r.coupon_code} applied`, { description: `You save ${formatMoney(r.coupon_discount, r.currency)}.` });
      setCoupon("");
      onPaid();
    } catch (e) { toast.error(errorMessage(e)); } finally { setApplying(false); }
  };
  const settled = inv.status === "paid" || inv.status === "waived";
  const pay = async () => {
    setBusy(true);
    try {
      const res = await payInvoice(inv, () => new Promise<boolean>((resolve) => setConfirm(() => resolve)));
      if (res) {
        toast.success(res.payment_mode === "test" ? "Test payment recorded" : "Payment successful", { description: "Your verified fix is unlocked in Repair jobs." });
        onPaid();
        nav("/app");
      }
    } catch (e) { toast.error(errorMessage(e, "Payment failed")); } finally { setBusy(false); }
  };
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
      <Card className={settled ? "mb-6 border-emerald-500/30" : "gradient-border mb-6"}>
        <CardContent className="flex flex-col gap-4 pt-5 md:flex-row md:items-center">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-electric-500/20 to-violet-600/20 text-electric-400">
            {settled ? <BadgeCheck className="h-5 w-5 text-emerald-400" /> : <CreditCard className="h-5 w-5" />}
          </div>
          <div className="flex-1">
            <p className="font-display font-semibold">
              {settled ? "Paid. Your deliverables are unlocked." : "Pay for this verified fix to receive it"}
            </p>
            <p className="text-sm text-muted-foreground">
              {tx("Invoice ")}{inv.number} · {inv.tier_label} · {formatMoney(inv.list_amount, inv.currency)}
              {inv.discount_amount > 0 && <> − {formatMoney(inv.discount_amount, inv.currency)}{tx(" late-delivery refund")}</>}
              {(inv.coupon_discount ?? 0) > 0 && <> − {formatMoney(inv.coupon_discount!, inv.currency)}{tx(" coupon ")}{inv.coupon_code}</>}
              {" = "}<b className="text-foreground">{formatMoney(inv.amount_due, inv.currency)}</b>
            </p>
            {inv.discount_reason && <p className="text-xs text-amber-500">{inv.discount_reason}</p>}
            {!settled && !inv.coupon_code && (
              <div className="mt-2 flex max-w-xs gap-2">
                <Input value={coupon} onChange={(e) => setCoupon(e.target.value.toUpperCase())} placeholder="Coupon code (e.g. STUDENT20)" className="h-8 text-xs" aria-label="Coupon code" />
                <Button size="sm" variant="outline" disabled={!coupon.trim()} loading={applying} onClick={applyCoupon}><Ticket className="h-3.5 w-3.5" />{tx("Apply")}</Button>
              </div>
            )}
            {settled && inv.paid_at && <p className="text-xs text-muted-foreground">{inv.payment_mode === "test" ? "Test payment (no money charged)" : inv.payment_mode === "prepaid" ? "Paid with your prepaid fix" : inv.payment_mode === "coupon" ? "Covered by your coupon" : `Paid via Razorpay · ${inv.provider_payment_id}`} · {formatDate(inv.paid_at)}</p>}
          </div>
          {settled && (
            <Button variant="outline" onClick={() => download(`/api/billing/invoices/${inv.id}/pdf`, `${inv.number}.pdf`)}><FileDown className="h-4 w-4" />{tx("GST invoice (PDF)")}</Button>
          )}
          {!settled && (
            <div className="flex flex-col items-stretch gap-1">
              <Button size="lg" loading={busy} onClick={pay}><ShieldCheck className="h-4 w-4" />{tx("Pay ")}{formatMoney(inv.amount_due, inv.currency)}</Button>
              <span className="text-center text-[11px] text-muted-foreground">{inv.payment_mode === "test" ? "Test mode · no real charge" : "UPI · Cards · Netbanking via Razorpay"}</span>
            </div>
          )}
        </CardContent>
      </Card>
      <Dialog open={!!confirm} onClose={() => { confirm?.(false); setConfirm(null); }} title="Test payment mode"
        description="Real payments are not configured (no Razorpay keys), so no money will be charged. This records a test payment so you can try the complete delivery flow.">
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => { confirm?.(false); setConfirm(null); }}>{tx("Cancel")}</Button>
          <Button onClick={() => { confirm?.(true); setConfirm(null); }}>{tx("Record test payment")}</Button>
        </div>
      </Dialog>
    </motion.div>
  );
}

export type { Invoice };
