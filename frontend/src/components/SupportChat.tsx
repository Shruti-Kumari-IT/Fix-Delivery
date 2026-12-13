import { t as tx } from "@/lib/i18n";
import { AnimatePresence, motion } from "framer-motion";
import { Headphones, Mail, MessageCircle, Send, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { cn } from "@/lib/utils";

interface Msg { id: number; sender: "customer" | "admin" | "bot"; body: string; created_at: string }

export function WhatsAppIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="currentColor" aria-hidden>
      <path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2Zm0 18.2c-1.5 0-3-.4-4.3-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2Zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.2-.4.2-.4.7-1.3.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2 5.2 5.2 0 0 0 1.1 2.7 11.8 11.8 0 0 0 4.5 4c1.7.7 2.3.8 3.2.6a2.7 2.7 0 0 0 1.8-1.2c.2-.6.2-1.1.2-1.2-.1-.1-.3-.2-.5-.3Z" />
    </svg>
  );
}

export function whatsappLink(number: string, text = "Hi, I have a question about Fix Delivery.") {
  return `https://wa.me/${number}?text=${encodeURIComponent(text)}`;
}

/** Floating live-support chat for signed-in customers (polls while open; unread badge while closed). */
export default function SupportChat({ whatsapp, supportEmail }: { whatsapp?: string | null; supportEmail: string }) {
  const [params, setParams] = useSearchParams();
  const [open, setOpen] = useState(params.get("chat") === "1");
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const unread = useApi<{ unread: number }>(open ? null : "/api/support/unread", { poll: 20000 });
  const msgs = useApi<{ messages: Msg[] }>(open ? "/api/support/messages" : null, { poll: 4000 });
  const end = useRef<HTMLDivElement>(null);
  const list = msgs.data?.messages ?? [];

  useEffect(() => {
    if (params.get("chat") === "1") {
      setOpen(true);
      params.delete("chat");
      setParams(params, { replace: true });
    }
  }, [params, setParams]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [list.length, open]);

  const send = async () => {
    const body = text.trim();
    if (!body) return;
    setSending(true);
    try {
      await api.post("/api/support/messages", { body });
      setText("");
      await msgs.reload();
    } catch (e) { toast.error(errorMessage(e)); } finally { setSending(false); }
  };

  return (
    <>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ opacity: 0, y: 30, rotateX: 25, scale: 0.92 }} animate={{ opacity: 1, y: 0, rotateX: 0, scale: 1 }}
            exit={{ opacity: 0, y: 24, rotateX: 18, scale: 0.94 }} transition={{ type: "spring", stiffness: 320, damping: 28 }}
            style={{ transformPerspective: 900, transformOrigin: "100% 100%" }}
            className="glass fixed bottom-24 right-4 z-50 flex h-[min(560px,75vh)] w-[min(380px,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border shadow-2xl shadow-electric-500/20 md:right-6"
            role="dialog" aria-label="Support chat">
            <div className="flex items-center gap-3 bg-gradient-to-r from-electric-500 to-violet-600 px-4 py-3 text-white">
              <span className="relative flex h-9 w-9 items-center justify-center rounded-full bg-white/20"><Headphones className="h-4 w-4" />
                <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border-2 border-violet-600 bg-emerald-400" /></span>
              <div className="flex-1 leading-tight"><p className="font-semibold">{tx("Fix Delivery support")}</p><p className="text-xs text-white/80">{tx("Instant answers · the team replies within a few hours")}</p></div>
              <button onClick={() => setOpen(false)} aria-label="Close chat" className="rounded-md p-1 hover:bg-white/15"><X className="h-4 w-4" /></button>
            </div>
            <div className="flex-1 space-y-2 overflow-y-auto p-4 text-sm">
              <div className="max-w-[85%] rounded-2xl rounded-tl-sm bg-muted px-3 py-2">{tx("Hi! Ask anything: finding or fixing bugs, uploads, payments, sign-in or alerts. You get an instant answer, and the team follows up if needed. 👋")}</div>
              {list.map((m) => (
                <motion.div key={m.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}
                  className={cn("max-w-[85%] whitespace-pre-wrap break-words rounded-2xl px-3 py-2",
                    m.sender === "customer" ? "ml-auto rounded-tr-sm bg-gradient-to-r from-electric-500 to-violet-600 text-white" : "rounded-tl-sm bg-muted")}>
                  {m.sender !== "customer" && <span className="mb-0.5 block text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">{m.sender === "bot" ? tx("Assistant") : tx("Support team")}</span>}
                  {m.body}
                  <span className={cn("mt-0.5 block text-[10px]", m.sender === "customer" ? "text-white/70" : "text-muted-foreground")}>
                    {new Date(m.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
                </motion.div>
              ))}
              <div ref={end} />
            </div>
            <div className="border-t p-3">
              <div className="flex gap-2">
                <textarea value={text} onChange={(e) => setText(e.target.value.slice(0, 2000))} rows={1} placeholder="Type your message…"
                  onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); } }}
                  className="max-h-28 min-h-[40px] flex-1 resize-none rounded-lg border bg-background/70 px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-ring" aria-label="Message" />
                <button onClick={send} disabled={sending || !text.trim()} aria-label="Send"
                  className="btn-3d flex h-10 w-10 items-center justify-center rounded-lg bg-gradient-to-r from-electric-500 to-violet-600 text-white disabled:opacity-50">
                  <Send className="h-4 w-4" /></button>
              </div>
              <div className="mt-2 flex items-center justify-center gap-4 text-xs text-muted-foreground">
                {whatsapp && <a href={whatsappLink(whatsapp)} target="_blank" rel="noreferrer" className="flex items-center gap-1 text-emerald-500 hover:underline"><WhatsAppIcon className="h-3.5 w-3.5" />{tx("WhatsApp us")}</a>}
                <a href={`mailto:${supportEmail}`} className="flex items-center gap-1 hover:text-primary"><Mail className="h-3.5 w-3.5" />{tx("Email")}</a>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
      <motion.button onClick={() => setOpen((o) => !o)} aria-label={open ? "Close support chat" : "Open support chat"}
        whileHover={{ scale: 1.08, rotate: -4 }} whileTap={{ scale: 0.94, y: 3 }}
        className="chat-bubble fixed bottom-6 right-4 z-50 flex h-14 w-14 items-center justify-center rounded-full bg-gradient-to-br from-electric-500 to-violet-600 text-white md:right-6">
        {open ? <X className="h-6 w-6" /> : <MessageCircle className="h-6 w-6" />}
        {!open && (unread.data?.unread ?? 0) > 0 && (
          <span className="absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-rose-500 px-1 text-[11px] font-bold">{unread.data!.unread}</span>
        )}
      </motion.button>
    </>
  );
}
