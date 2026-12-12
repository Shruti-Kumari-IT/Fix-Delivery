import { api } from "./api";
import type { Invoice } from "./types";

declare global {
  interface Window { Razorpay?: any }
}

function loadRazorpay(): Promise<void> {
  if (window.Razorpay) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://checkout.razorpay.com/v1/checkout.js";
    s.onload = () => resolve();
    s.onerror = () => reject(new Error("Could not load Razorpay Checkout. Check your internet connection."));
    document.body.appendChild(s);
  });
}

export const formatMoney = (amount: number, currency = "INR") =>
  new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", { style: "currency", currency, maximumFractionDigits: 0 }).format(amount);

/**
 * Pay an invoice. Real mode opens Razorpay Checkout (UPI, cards, netbanking, wallets) and verifies the signature
 * on the server. Test mode (no Razorpay keys configured) records a clearly labelled test payment: no money moves.
 */
export async function payInvoice(inv: Invoice, confirmTest: () => Promise<boolean>): Promise<Invoice | null> {
  const co = (await api.post(`/api/billing/invoices/${inv.id}/checkout`)).data;
  if (co.mode === "test") {
    if (!(await confirmTest())) return null;
    return (await api.post(`/api/billing/invoices/${inv.id}/pay-test`)).data;
  }
  await loadRazorpay();
  return new Promise((resolve, reject) => {
    const rzp = new window.Razorpay({
      key: co.key_id, order_id: co.order_id, amount: co.amount, currency: co.currency, name: co.name,
      description: co.description, prefill: co.prefill, theme: { color: "#2f6bff" },
      handler: async (resp: { razorpay_order_id: string; razorpay_payment_id: string; razorpay_signature: string }) => {
        try { resolve((await api.post(`/api/billing/invoices/${inv.id}/verify`, resp)).data); } catch (e) { reject(e); }
      },
      modal: { ondismiss: () => resolve(null) },
    });
    rzp.on("payment.failed", (r: any) => reject(new Error(r?.error?.description || "Payment failed")));
    rzp.open();
  });
}
