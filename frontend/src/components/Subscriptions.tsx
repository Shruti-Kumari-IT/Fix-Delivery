import { t as tx } from "@/lib/i18n";
import { motion } from "framer-motion";
import { CheckCircle2, CreditCard, FileDown, QrCode, ShieldCheck, Sparkles, Ticket } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { api, download, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { formatMoney } from "@/lib/payments";
import { formatDate } from "@/lib/utils";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Dialog, Field, Input, Select, Tabs } from "./ui";

interface Plan { plan: string; kind: "subscription" | "fix_pack"; tier?: string; name: string; description: string; features: string[]; price_per_service: number }
interface PlansResp { currency: string; plans: Plan[]; upi: { qr_available: boolean; upi_id: string | null; payee: string }; razorpay_available: boolean; support: { name: string; email: string } }
export interface Sub { id: number; plan: string; plan_name: string; services: number; months: number; amount: number; currency: string; method: string; reference: string; status: string; admin_note: string; starts_at: string | null; ends_at: string | null; created_at: string; owner_email?: string | null; kind?: string; credits_left?: number | null; number?: string; coupon_code?: string | null; coupon_discount?: number }

const STATUS: Record<string, [string, any]> = {
  active: ["Active", "success"], pending_verification: ["Verifying payment", "warning"], pending_payment: ["Awaiting payment", "neutral"],
  rejected: ["Payment not verified", "danger"], expired: ["Expired", "neutral"],
};

function loadRazorpay(): Promise<void> {
  if ((window as any).Razorpay) return Promise.resolve();
  return new Promise((res, rej) => { const s = document.createElement("script"); s.src = "https://checkout.razorpay.com/v1/checkout.js"; s.onload = () => res(); s.onerror = () => rej(new Error("Could not load Razorpay")); document.body.appendChild(s); });
}

export default function Subscriptions() {
  const plans = useApi<PlansResp>("/api/billing/plans");
  const subs = useApi<Sub[]>("/api/billing/subscriptions");
  const [plan, setPlan] = useState<Plan | null>(null);
  const [services, setServices] = useState(1);
  const [months, setMonths] = useState(1);
  const [method, setMethod] = useState<"upi_qr" | "razorpay">("upi_qr");
  const [utr, setUtr] = useState("");
  const [busy, setBusy] = useState(false);
  const p = plans.data;
  const [coupon, setCoupon] = useState("");
  const [applied, setApplied] = useState<{ code: string; discount: number; gross: number } | null>(null);
  const gross = plan ? plan.price_per_service * services * months : 0;
  const couponOk = applied && applied.gross === gross;
  const total = gross - (couponOk ? applied!.discount : 0);
  const checkCoupon = async () => {
    try {
      const r = (await api.post("/api/billing/coupons/validate", { code: coupon, amount: gross, target: plan?.kind === "fix_pack" ? "fixes" : "subscriptions" })).data;
      setApplied({ code: r.code, discount: r.discount, gross });
      toast.success(`Coupon ${r.code} applied`, { description: r.description || undefined });
    } catch (e) { setApplied(null); toast.error(errorMessage(e)); }
  };
  const upiReady = !!(p?.upi.qr_available || p?.upi.upi_id);
  const upiLink = p?.upi.upi_id ? `upi://pay?pa=${encodeURIComponent(p.upi.upi_id)}&pn=${encodeURIComponent(p.upi.payee)}&am=${total}&cu=INR&tn=${encodeURIComponent("Fix Delivery " + (plan?.name ?? ""))}` : null;

  const [params, setParams] = useSearchParams();
  const nav = useNavigate();
  useEffect(() => {
    const want = params.get("plan");
    if (want && p) {
      const pl = p.plans.find((x) => x.plan === want);
      if (pl) open(pl);
      params.delete("plan");
      setParams(params, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p, params]);
  const isPack = plan?.kind === "fix_pack";
  const open = (pl: Plan) => { setPlan(pl); setServices(1); setMonths(1); setUtr(""); setCoupon(""); setApplied(null); setMethod(upiReady || !p?.razorpay_available ? "upi_qr" : "razorpay"); };
  const submit = async () => {
    if (!plan) return;
    setBusy(true);
    try {
      const r = (await api.post("/api/billing/subscriptions", { plan: plan.plan, services, months, method, reference: utr, coupon: couponOk ? applied!.code : "" })).data;
      if (r.status === "active") {
        toast.success("Fully covered by your coupon. It is active now!"); setPlan(null); nav("/app"); return;
      }
      if (method === "upi_qr") {
        toast.success("Payment submitted for verification", { description: `Your ${plan.kind === "fix_pack" ? "prepaid fix" : "subscription"} activates as soon as we confirm the transaction. You will get an email.` });
        setPlan(null); nav("/app"); return;
      }
      await loadRazorpay();
      const rp = r.razorpay;
      const rzp = new (window as any).Razorpay({ key: rp.key_id, order_id: rp.order_id, amount: rp.amount, currency: rp.currency, name: rp.name,
        description: rp.description, prefill: rp.prefill, theme: { color: "#2f6bff" },
        handler: async (resp: any) => {
          try { await api.post(`/api/billing/subscriptions/${r.id}/verify`, resp); toast.success(plan.kind === "fix_pack" ? "Payment verified. Your prepaid fix is ready to use." : "Payment verified. Your subscription is active."); setPlan(null); nav("/app"); }
          catch (e) { toast.error(errorMessage(e)); }
        } });
      rzp.on("payment.failed", (x: any) => toast.error(x?.error?.description || "Payment failed"));
      rzp.open();
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };

  return (
    <div className="mt-6">
      <h2 className="mb-1 flex items-center gap-2 font-display text-xl font-bold"><Sparkles className="h-5 w-5 text-violet-400" />{tx("Subscriptions")}</h2>
      <p className="mb-4 text-sm text-muted-foreground">{tx("Monthly plans per service. Pay by scanning our UPI QR code")}{p?.razorpay_available ? " or online with Razorpay" : ""}.</p>
      <div className="grid gap-4 md:grid-cols-2">
        {p?.plans.filter((pl) => pl.kind !== "fix_pack").map((pl, i) => (
          <motion.div key={pl.plan} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.08 }}>
            <Card className={pl.plan === "fix_patch" ? "gradient-border h-full" : "h-full"}>
              <CardHeader><CardTitle>{tx(pl.name)}</CardTitle><CardDescription>{tx(pl.description)}</CardDescription></CardHeader>
              <CardContent>
                <p className="font-display text-3xl font-extrabold">{formatMoney(pl.price_per_service, p.currency)}<span className="text-sm font-medium text-muted-foreground">{tx(" / service / month")}</span></p>
                <ul className="my-4 space-y-1.5 text-sm">{pl.features.map((f) => <li key={f} className="flex gap-2"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />{tx(f)}</li>)}</ul>
                <Button className="w-full h-auto min-h-10 whitespace-normal py-2 text-center leading-snug" variant={pl.plan === "fix_patch" ? "default" : "outline"} onClick={() => open(pl)}><QrCode className="h-4 w-4" />{tx("Subscribe")}</Button>
              </CardContent>
            </Card>
          </motion.div>
        ))}
      </div>

      {(subs.data?.length ?? 0) > 0 && (
        <Card className="mt-4">
          <CardHeader><CardTitle>{tx("My subscriptions & prepaid fixes")}</CardTitle></CardHeader>
          <CardContent className="space-y-2">
            {subs.data!.map((s) => (
              <div key={s.id} className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm">
                <b>{s.plan_name}</b><span className="text-muted-foreground">{s.kind === "fix_pack" ? `${s.services} fix(es)${s.status === "active" && s.credits_left != null ? ` · ${s.credits_left} left` : ""}` : `${s.services} service(s) · ${s.months} month(s)`} · {formatMoney(s.amount, s.currency)}</span>
                <span className="text-xs text-muted-foreground">{s.method === "upi_qr" ? `UPI ref ${s.reference}` : s.method === "coupon" ? `Coupon ${s.reference}` : `Razorpay ${s.reference || ""}`}</span>
                <span className="ml-auto flex items-center gap-2">{s.ends_at && s.status === "active" && <span className="text-xs text-muted-foreground">{tx("until ")}{formatDate(s.ends_at)}</span>}
                  <Badge tone={STATUS[s.status]?.[1] ?? "neutral"}>{STATUS[s.status]?.[0] ?? s.status}</Badge>
                  {(s.status === "active" || s.status === "expired") && <Button size="sm" variant="outline" onClick={() => download(`/api/billing/subscriptions/${s.id}/pdf`, `${s.number ?? "receipt"}.pdf`)}><FileDown className="h-3.5 w-3.5" />{tx("PDF")}</Button>}</span>
                {s.admin_note && <p className="w-full text-xs text-muted-foreground">{s.admin_note}</p>}
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <Dialog open={!!plan} onClose={() => setPlan(null)} title={isPack ? `Buy ${plan?.name ?? ""}` : `Subscribe to ${plan?.name ?? ""}`} description={isPack ? "Pay now; the credit is used automatically when you approve a verified fix of this tier." : "Choose the number of services and months, then pay."} className="max-w-xl">
        {plan && p && (
          <div className="space-y-4">
            {isPack ? (
              <Field label="Number of fixes" hint={`${formatMoney(plan.price_per_service, p.currency)} per verified fix · valid for 12 months`}>
                <Input type="number" min={1} max={100} value={services} onChange={(e) => setServices(Math.max(1, Math.min(100, +e.target.value || 1)))} />
              </Field>
            ) : (
            <div className="grid grid-cols-2 gap-3">
              <Field label="Services"><Input type="number" min={1} max={100} value={services} onChange={(e) => setServices(Math.max(1, Math.min(100, +e.target.value || 1)))} /></Field>
              <Field label="Months"><Select value={months} onChange={(e) => setMonths(+e.target.value)}>{[1, 3, 6, 12].map((m) => <option key={m} value={m}>{m}{tx(" month")}{m > 1 ? "s" : ""}</option>)}</Select></Field>
            </div>
            )}
            <div className="flex gap-2">
              <Input value={coupon} onChange={(e) => { setCoupon(e.target.value.toUpperCase()); setApplied(null); }} placeholder="Coupon code (optional)" aria-label="Coupon code" />
              <Button variant="outline" disabled={!coupon.trim()} onClick={checkCoupon}><Ticket className="h-4 w-4" />{tx("Apply")}</Button>
            </div>
            <div className="flex items-center justify-between rounded-lg bg-muted/40 p-3"><span className="text-sm text-muted-foreground">{tx("Total to pay")}
              {couponOk && <span className="block text-xs text-emerald-500">{applied!.code}: −{formatMoney(applied!.discount, p.currency)} <s className="text-muted-foreground">{formatMoney(gross, p.currency)}</s></span>}</span>
              <span className="font-display text-2xl font-bold">{formatMoney(total, p.currency)}</span></div>
            {p.razorpay_available && <Tabs<"upi_qr" | "razorpay"> value={method} onChange={setMethod} tabs={[...(upiReady ? [{ value: "upi_qr" as const, label: "Scan QR (UPI)" }] : []), { value: "razorpay", label: "Pay online (Razorpay)" }]} />}
            {method === "upi_qr" && (upiReady ? (
              <div className="space-y-3">
                <div className="flex flex-col items-center gap-2 rounded-xl border bg-white p-4 text-slate-900">
                  {p.upi.qr_available ? <img src="/api/billing/qr" alt="UPI payment QR code" className="h-56 w-56 object-contain" /> : <QrCode className="h-20 w-20 text-slate-400" />}
                  <p className="text-sm font-semibold">{tx("Scan with any UPI app and pay ")}{formatMoney(total, p.currency)}</p>
                  {p.upi.upi_id && <p className="text-xs">{tx("UPI ID: ")}<b>{p.upi.upi_id}</b> · {p.upi.payee}</p>}
                  {upiLink && <a href={upiLink} className="text-xs text-blue-600 underline md:hidden">{tx("Open UPI app")}</a>}
                </div>
                <Field label="UPI transaction ID / UTR" hint="After paying, copy the 12-digit UTR / transaction ID from your UPI app and paste it here.">
                  <Input value={utr} onChange={(e) => setUtr(e.target.value)} placeholder="e.g. 434512345678" />
                </Field>
                <p className="text-xs text-muted-foreground"><ShieldCheck className="mr-1 inline h-3 w-3" />{tx("Your ")}{isPack ? "prepaid fix" : "subscription"}{tx(" activates once we confirm the payment in our account (usually within a few hours). Questions: ")}{p.support.name}, {p.support.email}</p>
                <Button className="w-full" loading={busy} disabled={utr.trim().length < 6} onClick={submit}>{tx("I have paid: submit for verification")}</Button>
              </div>
            ) : <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm">{tx("UPI QR payment is not set up yet. Please contact ")}{p.support.email}.</p>)}
            {method === "razorpay" && <Button className="w-full" size="lg" loading={busy} onClick={submit}><CreditCard className="h-4 w-4" />{tx("Pay ")}{formatMoney(total, p.currency)}{tx(" with Razorpay")}</Button>}
          </div>
        )}
      </Dialog>
    </div>
  );
}
