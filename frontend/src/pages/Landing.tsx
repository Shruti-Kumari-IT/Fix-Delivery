import { LangToggle, t as tx } from "@/lib/i18n";
import { AnimatePresence, motion, useReducedMotion, useScroll, useTransform } from "framer-motion";
import { ArrowRight, BadgeCheck, CreditCard, Mail, Bot, Boxes, Bug, CheckCircle2, ClipboardCheck, Clock, FlaskConical, GitPullRequest,
  Lock, Moon, PackageCheck, QrCode, Search, ShieldCheck, Sparkles, Sun, Timer, Wrench, Zap } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Logo } from "@/components/common";
import { Stars } from "@/components/ReviewCard";
import { WhatsAppIcon, whatsappLink } from "@/components/SupportChat";
import { Tilt } from "@/components/Tilt";
import { Hero3D } from "@/three";
import { Button } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import type { SystemInfo } from "@/lib/types";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";

function Particles() {
  const ref = useRef<HTMLCanvasElement>(null);
  const reduce = useReducedMotion();
  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const ctx = c.getContext("2d");
    if (!ctx) return;
    let raf = 0;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const resize = () => { c.width = c.offsetWidth * dpr; c.height = c.offsetHeight * dpr; };
    resize();
    window.addEventListener("resize", resize);
    const n = window.innerWidth < 640 ? 22 : 48;
    const pts = Array.from({ length: n }, () => ({ x: Math.random(), y: Math.random(), vx: (Math.random() - 0.5) * 0.0004, vy: (Math.random() - 0.5) * 0.0004, r: Math.random() * 1.6 + 0.4 }));
    const draw = () => {
      ctx.clearRect(0, 0, c.width, c.height);
      for (const p of pts) {
        if (!reduce) { p.x = (p.x + p.vx + 1) % 1; p.y = (p.y + p.vy + 1) % 1; }
        ctx.beginPath();
        ctx.arc(p.x * c.width, p.y * c.height, p.r * dpr, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(143,177,255,0.55)";
        ctx.fill();
      }
      for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j++) {
        const dx = (pts[i].x - pts[j].x) * c.width, dy = (pts[i].y - pts[j].y) * c.height;
        const d = Math.hypot(dx, dy);
        if (d < 120 * dpr) {
          ctx.strokeStyle = `rgba(124,58,237,${0.14 * (1 - d / (120 * dpr))})`;
          ctx.beginPath(); ctx.moveTo(pts[i].x * c.width, pts[i].y * c.height); ctx.lineTo(pts[j].x * c.width, pts[j].y * c.height); ctx.stroke();
        }
      }
      if (!reduce) raf = requestAnimationFrame(draw);
    };
    draw();
    return () => { cancelAnimationFrame(raf); window.removeEventListener("resize", resize); };
  }, [reduce]);
  return <canvas ref={ref} className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden />;
}

function RevealText({ text, className, delay = 0 }: { text: string; className?: string; delay?: number }) {
  return (
    <span className={className}>
      {text.split(" ").map((w, i) => (
        <span key={i} className="inline-block overflow-hidden pb-1 align-bottom">
          <motion.span className="inline-block" initial={{ y: "110%" }} animate={{ y: 0 }} transition={{ delay: delay + i * 0.06, duration: 0.7, ease: [0.22, 1, 0.36, 1] }}>
            {w}{"\u00a0"}
          </motion.span>
        </span>
      ))}
    </span>
  );
}

const PIPE = [
  { icon: Search, label: "Bug located", text: "Root cause located in app/pricing.py · apply_coupon()" },
  { icon: Boxes, label: "Error Twin", text: "TW-8F3A21 · no network · mocks: payments, smtp" },
  { icon: Bug, label: "Reproduced", text: "test_fd_reproduces_null_coupon FAILED (TypeError)" },
  { icon: Wrench, label: "Fix applied", text: "+2 −0 lines in 1 file, inside the twin only" },
  { icon: FlaskConical, label: "Tests", text: "reproduction PASSED · 7/7 regression PASSED" },
  { icon: BadgeCheck, label: "Verified", text: "Signed evidence pack ready for your approval" },
];

/** Marketing illustration of the pipeline (auto-cycling; not a live job). */
function PipelineIllustration() {
  const [step, setStep] = useState(0);
  const reduce = useReducedMotion();
  useEffect(() => {
    if (reduce) { setStep(PIPE.length - 1); return; }
    const t = setInterval(() => setStep((s) => (s + 1) % (PIPE.length + 2)), 1400);
    return () => clearInterval(t);
  }, [reduce]);
  return (
    <div className="gradient-border relative rounded-2xl bg-navy-950/80 p-5 text-slate-200 shadow-2xl shadow-electric-500/10 backdrop-blur-xl">
      <div className="mb-4 flex items-center justify-between">
        <div className="flex items-center gap-2 text-xs"><span className="h-2 w-2 animate-pulse rounded-full bg-emerald-400" /><span className="font-mono text-slate-400">{tx("FD-7C21A9E04B · Express")}</span></div>
        <span className="rounded-full bg-white/5 px-2 py-0.5 text-[10px] text-slate-400">{tx("illustration")}</span>
      </div>
      <div className="space-y-2">
        {PIPE.map((p, i) => {
          const state = i < step ? "done" : i === step ? "active" : "todo";
          return (
            <motion.div key={p.label} animate={{ opacity: state === "todo" ? 0.35 : 1 }} className={cn("flex items-center gap-3 rounded-lg border px-3 py-2.5 transition-colors",
              state === "active" ? "border-electric-500/50 bg-electric-500/10" : state === "done" ? "border-emerald-500/20 bg-emerald-500/[0.06]" : "border-white/5 bg-white/[0.02]")}>
              <div className={cn("flex h-7 w-7 shrink-0 items-center justify-center rounded-md", state === "done" ? "bg-emerald-500/20 text-emerald-300" : state === "active" ? "bg-electric-500/20 text-electric-300" : "bg-white/5 text-slate-500")}>
                {state === "done" ? <CheckCircle2 className="h-4 w-4" /> : <p.icon className={cn("h-4 w-4", state === "active" && "animate-pulse")} />}
              </div>
              <div className="min-w-0">
                <p className="text-xs font-semibold">{tx(p.label)}</p>
                <AnimatePresence>{state !== "todo" && <motion.p initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} className="truncate font-mono text-[11px] text-slate-400">{p.text}</motion.p>}</AnimatePresence>
              </div>
            </motion.div>
          );
        })}
      </div>
    </div>
  );
}

const FEATURES = [
  { icon: Boxes, title: "Error Twins", text: "Every repair runs in a throwaway, isolated copy of just the broken part of your service: no network, synthetic data, mocked payment and email APIs." },
  { icon: Bug, title: "Proof, not promises", text: "No failing test, no fix. A reproduction test must fail before the change and pass after it, with your full regression suite still green." },
  { icon: Bot, title: "Built-in repair engine", text: "Bug Region Isolation pinpoints the faulty lines, then proven fix patterns are tested one by one. Only a fix that passes your tests is delivered: no AI bill, no guesswork." },
  { icon: Lock, title: "Guarded by design", text: "At most 3 files and 60 lines. No edits to tests, CI or dependencies. Hidden instructions in logs are detected and ignored." },
  { icon: ClipboardCheck, title: "You approve every change", text: "Review the diff, test evidence and security warnings. Nothing is merged or deployed automatically." },
  { icon: ShieldCheck, title: "Nightly patch guard", text: "Vulnerable dependencies are upgraded in a twin, tested, and delivered as a pull request for approval." },
];

const TIERS = [
  { name: "Express", tier: "express", time: "4 hours", price: "₹10,000", best: "Critical production bugs", icon: Zap, featured: true },
  { name: "Standard", tier: "standard", time: "24 hours", price: "₹6,000", best: "Normal bugs", icon: Clock },
  { name: "Planned", tier: "planned", time: "3 days", price: "₹2,000", best: "Minor bugs, security upgrades", icon: Timer },
];

export default function Landing() {
  const { theme, toggle } = useTheme();
  const { user } = useAuth();
  const { scrollYProgress } = useScroll();
  const heroY = useTransform(scrollYProgress, [0, 0.3], [0, -60]);
  // Logged-in visitors go straight to the purchase; others sign up first and are then sent there.
  const buyLink = (target: string) => (user ? target : `/register?next=${encodeURIComponent(target)}`);
  const { data: sys } = useApi<SystemInfo>("/api/system/info");
  const { data: reviews } = useApi<PublicReviews>("/api/reviews/public");
  const wa = sys?.support.whatsapp;
  return (
    <div className="relative min-h-screen overflow-x-hidden bg-background">
      {wa && (
        <a href={whatsappLink(wa)} target="_blank" rel="noreferrer" aria-label="Chat with us on WhatsApp"
          className="float-y fixed bottom-6 right-5 z-50 flex h-14 w-14 items-center justify-center rounded-full bg-emerald-500 text-white shadow-[0_6px_0_0_#047857,0_18px_40px_-12px_rgba(16,185,129,.8)] transition hover:scale-110">
          <WhatsAppIcon className="h-7 w-7" />
        </a>
      )}
      <header className="glass fixed inset-x-0 top-0 z-50 border-b border-border/50">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-5">
          <Logo />
          <nav className="hidden items-center gap-7 text-sm text-muted-foreground md:flex">
            <a href="#how" className="hover:text-foreground">{tx("How it works")}</a>
            <a href="#features" className="hover:text-foreground">{tx("Features")}</a>
            <a href="#pricing" className="hover:text-foreground">{tx("Pricing")}</a>
            <a href="#security" className="hover:text-foreground">{tx("Security")}</a>
            <a href="#contact" className="hover:text-foreground">{tx("Contact")}</a>
          </nav>
          <div className="flex items-center gap-2">
            <LangToggle />
            <Button variant="ghost" size="icon" onClick={toggle} aria-label="Toggle theme">{theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}</Button>
            {user ? <Link to="/app"><Button size="sm">{tx("Open dashboard")}</Button></Link> : (
              <>
                <Link to="/login" className="hidden sm:block"><Button variant="ghost" size="sm">{tx("Sign in")}</Button></Link>
                <Link to="/register"><Button size="sm">{tx("Get started")}</Button></Link>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="relative overflow-hidden pt-32 pb-24 md:pt-40">
        <div className="absolute inset-0 -z-0">
          <div className="absolute inset-0 bg-[radial-gradient(ellipse_80%_60%_at_50%_-10%,rgba(47,107,255,0.28),transparent)]" />
          <motion.div className="absolute -left-32 top-24 h-[28rem] w-[28rem] rounded-full bg-violet-600/20 blur-3xl" animate={{ x: [0, 40, 0], y: [0, 30, 0] }} transition={{ duration: 14, repeat: Infinity }} />
          <motion.div className="absolute -right-24 top-10 h-[26rem] w-[26rem] rounded-full bg-electric-500/20 blur-3xl" animate={{ x: [0, -30, 0], y: [0, 40, 0] }} transition={{ duration: 16, repeat: Infinity }} />
          <div className="grid-bg absolute inset-0 opacity-30 [mask-image:radial-gradient(ellipse_at_center,black,transparent_75%)]" />
          <Particles />
        </div>
        <motion.div style={{ y: heroY }} className="relative mx-auto grid max-w-7xl grid-cols-1 items-center gap-10 px-5 lg:grid-cols-2 [&>*]:min-w-0">
          <div>
            <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="mb-6 inline-flex items-center gap-2 rounded-full border border-electric-500/30 bg-electric-500/10 px-3 py-1 text-xs font-medium text-electric-300">
              <Sparkles className="h-3.5 w-3.5" />{tx("Error-Twin bug repair service")}
            </motion.div>
            <h1 className="text-3d font-display text-4xl font-extrabold leading-[1.05] tracking-tight sm:text-5xl lg:text-6xl">
              <RevealText text={tx("Bugs fixed, tested and")} />
              <br />
              <span className="text-gradient"><RevealText text={tx("delivered with proof.")} delay={0.3} /></span>
            </h1>
            <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.7 }} className="mt-6 max-w-xl text-lg text-muted-foreground">
              {tx("Upload your project. Fix Delivery finds bugs, reproduces each one in an isolated Error Twin, fixes it with its built-in repair engine, and proves the fix with before-and-after tests. Nothing touches production until you approve.")}
            </motion.p>
            <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.9 }} className="mt-8 flex flex-wrap gap-3">
              <Link to={user ? "/app" : "/register"}>
                <Button size="lg" className="group">{tx("Start a free repair")}<ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" /></Button>
              </Link>
              <a href="#how"><Button size="lg" variant="outline">{tx("See how it works")}</Button></a>
            </motion.div>
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.1 }} className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-sm text-muted-foreground">
              {["Failing test before, passing after", "No real data in twins", "You approve every change"].map((t) => (
                <span key={t} className="flex items-center gap-1.5"><CheckCircle2 className="h-4 w-4 text-emerald-400" />{tx(t)}</span>
              ))}
            </motion.div>
          </div>
          {/* 3D design beside the headline, same row, nothing overlapping */}
          <motion.div initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.4, duration: 0.9, ease: [0.22, 1, 0.36, 1] }}
            className="relative h-72 sm:h-96 lg:h-[520px]">
            <div className="absolute inset-0"><Hero3D /></div>
          </motion.div>
        </motion.div>
      </section>

      {/* How it works */}
      <section id="how" className="relative border-y bg-muted/20 py-24">
        <div className="mx-auto max-w-7xl px-5">
          <div className="grid grid-cols-1 items-center gap-10 lg:grid-cols-2 [&>*]:min-w-0">
            <SectionTitle eyebrow="How an order works" title="Like a courier, but for bug fixes" text="The delivery clock starts only once your bug is reproduced, the way a courier promises a date only after pickup." />
            <motion.div initial={{ opacity: 0, y: 30 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, margin: "-60px" }} transition={{ duration: 0.7 }}>
              <Tilt max={6} depth={30}><PipelineIllustration /></Tilt>
            </motion.div>
          </div>
          <div className="relative mt-14 grid gap-4 md:grid-cols-3 lg:grid-cols-5">
            {[{ i: PackageCheck, t: "Upload", d: "Error log or stack trace, plus your project (ZIP or GitHub)." },
              { i: Boxes, t: "Twin built", d: "Isolated sandbox with mocks and synthetic data." },
              { i: Bug, t: "Reproduced", d: "A test that fails exactly like production." },
              { i: FlaskConical, t: "Fixed & verified", d: "Minimal fix; reproduction and regression tests pass." },
              { i: GitPullRequest, t: "Delivered", d: "You approve; we open a PR or hand you the patch." }].map((s, idx) => (
              <motion.div key={s.t} initial={{ opacity: 0, rotateY: -60, z: -80 }} whileInView={{ opacity: 1, rotateY: 0, z: 0 }} viewport={{ once: true, margin: "-60px" }} transition={{ delay: idx * 0.12, duration: 0.7 }}
                whileHover={{ y: -8, rotateX: 6 }} style={{ transformPerspective: 900 }} className="depth-shadow group relative rounded-xl border bg-card p-5">
                <div className="mb-3 flex items-center justify-between">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-gradient-to-br from-electric-500/20 to-violet-600/20 text-electric-400 transition-transform group-hover:scale-110"><s.i className="h-5 w-5" /></div>
                  <span className="font-mono text-xs text-muted-foreground">0{idx + 1}</span>
                </div>
                <p className="font-display font-semibold">{tx(s.t)}</p>
                <p className="mt-1 text-sm text-muted-foreground">{tx(s.d)}</p>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      {/* Features */}
      <section id="features" className="py-24">
        <div className="mx-auto max-w-7xl px-5">
          <SectionTitle eyebrow="Platform" title="Everything needed to ship a fix you can trust" />
          <div className="mt-14 grid gap-5 md:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((f, i) => (
              <motion.div key={f.title} initial={{ opacity: 0, y: 24, rotateX: 20 }} whileInView={{ opacity: 1, y: 0, rotateX: 0 }} viewport={{ once: true, margin: "-60px" }} transition={{ delay: (i % 3) * 0.08, duration: 0.6 }}
                style={{ transformPerspective: 900 }}><Tilt max={10} depth={20}><div className="depth-shadow group relative h-full overflow-hidden rounded-xl border bg-card p-6">
                <div className="absolute -right-16 -top-16 h-40 w-40 rounded-full bg-electric-500/10 blur-2xl transition-all duration-500 group-hover:bg-violet-500/20" />
                <f.icon className="relative mb-4 h-6 w-6 text-electric-400" />
                <h3 className="relative font-display text-lg font-semibold">{tx(f.title)}</h3>
                <p className="relative mt-2 text-sm leading-relaxed text-muted-foreground">{tx(f.text)}</p>
              </div></Tilt></motion.div>
            ))}
          </div>
        </div>
      </section>

      {/* Security */}
      <section id="security" className="relative overflow-hidden border-y bg-navy-950 py-24 text-slate-200">
        <div className="grid-bg absolute inset-0 opacity-10" />
        <div className="relative mx-auto grid max-w-7xl gap-12 px-5 lg:grid-cols-2">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-electric-300">{tx("Security first")}</p>
            <h2 className="mt-3 font-display text-3xl font-bold text-white md:text-4xl">{tx("AI and experts work only in twins. Only your approval changes production.")}</h2>
            <p className="mt-4 text-slate-400">{tx("Uploaded code is treated as untrusted. It runs only inside Docker twins with no network, CPU, memory and time limits, dropped capabilities and a read-only filesystem.")}</p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {["Secrets and .env files never enter a twin", "Logs are data: hidden instructions are flagged", "Fix size limits and blocked dangerous calls", "Signed twin-deletion and verification records", "ZIP-slip and archive-bomb protection", "Role-based access and full audit log"].map((t, i) => (
              <motion.div key={t} initial={{ opacity: 0, scale: 0.96 }} whileInView={{ opacity: 1, scale: 1 }} viewport={{ once: true }} transition={{ delay: i * 0.06 }}
                className="flex items-start gap-2 rounded-lg border border-white/10 bg-white/[0.03] p-4 text-sm">
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />{tx(t)}
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      {/* Pricing */}
      <section id="pricing" className="py-24">
        <div className="mx-auto max-w-6xl px-5">
          <SectionTitle eyebrow="Delivery tiers" title="Pay per verified fix" text="Triage is free. A late fix is refunded 50%. Not reproduced? You get a root-cause report at no charge." />
          <div className="mt-14 grid gap-5 md:grid-cols-3">
            {TIERS.map((t, i) => (
              <motion.div key={t.name} initial={{ opacity: 0, y: 24 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.1 }}><Tilt max={9} depth={30}>
                <div className={cn("depth-shadow relative h-full rounded-2xl border bg-card p-7", t.featured && "gradient-border glow")}>
                {t.featured && <span className="absolute -top-3 left-6 rounded-full bg-gradient-to-r from-electric-500 to-violet-600 px-3 py-0.5 text-xs font-semibold text-white">{tx("Most urgent")}</span>}
                <t.icon className="h-6 w-6 text-electric-400" />
                <h3 className="mt-4 font-display text-xl font-bold">{tx(t.name)}</h3>
                <p className="text-sm text-muted-foreground">{tx("Delivered within ")}{t.time}</p>
                <p className="mt-5 font-display text-4xl font-extrabold">{t.price}<span className="text-base font-medium text-muted-foreground">{tx(" / fix")}</span></p>
                <p className="text-sm text-muted-foreground">{tx(t.best)}</p>
                <Link to={buyLink(`/app/billing?plan=fix_${t.tier}`)}><Button className="shine mt-6 w-full h-auto min-h-10 whitespace-normal py-2 text-center leading-snug" variant={t.featured ? "default" : "outline"}><QrCode className="h-4 w-4 shrink-0" />{tx("Buy ")}{tx(t.name)}{tx(": scan UPI QR or pay online")}</Button></Link>
              </div></Tilt></motion.div>
            ))}
          </div>
          <motion.div initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} className="mt-10 rounded-2xl border bg-card p-6 md:p-8">
            <h3 className="flex items-center gap-2 font-display text-xl font-bold"><CreditCard className="h-5 w-5 text-electric-400" />{tx("Where do I pay?")}</h3>
            <p className="mt-1 text-sm text-muted-foreground">{tx("Either buy a prepaid fix now with the buttons above (UPI QR or Razorpay), or report the issue first and pay only after the fix is verified and approved by you.")}</p>
            <div className="mt-5 grid gap-3 md:grid-cols-4">
              {[["1", "Report & choose a tier", "Triage, analysis and reproduction are free."],
                ["2", "Review the verified fix", "See the diff and test proof. Rejecting costs nothing."],
                ["3", "Approve & pay", "A prepaid fix is used automatically; otherwise pay from the job or Billing: UPI QR, cards, netbanking or wallets."],
                ["4", "Receive the fix", "Paying unlocks the patched project ZIP or a GitHub pull request."]].map(([n, t, d]) => (
                <div key={n} className="rounded-xl border bg-background/50 p-4">
                  <span className="flex h-7 w-7 items-center justify-center rounded-full bg-gradient-to-br from-electric-500 to-violet-600 text-xs font-bold text-white">{tx(n)}</span>
                  <p className="mt-3 font-semibold">{tx(t)}</p><p className="mt-1 text-sm text-muted-foreground">{tx(d)}</p>
                </div>
              ))}
            </div>
            <p className="mt-4 text-xs text-muted-foreground">{tx("Late delivery? The 50% refund is applied to the invoice automatically. Not reproduced? No invoice is created and a prepaid fix is not used.")}</p>
          </motion.div>
          <div className="mt-10 grid gap-5 md:grid-cols-2">
            {[["Fix + Patch", "₹20,000", "Unlimited triage, Standard-tier fixes and nightly security patches, for teams with 5+ services.", "fix_patch"],
              ["Patch Guard", "₹12,000", "Security patching only: nightly scans and weekly verified upgrade deliveries.", "patch_guard"]].map(([n, pr, d, plan], i) => (
              <motion.div key={n} initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.1 }}
                className={cn("rounded-2xl border bg-card p-6", i === 0 && "gradient-border")}>
                <p className="text-xs font-semibold uppercase tracking-wider text-violet-400">{tx("Subscription")}</p>
                <h3 className="mt-1 font-display text-xl font-bold">{tx(n)}</h3>
                <p className="mt-2 font-display text-3xl font-extrabold">{pr}<span className="text-sm font-medium text-muted-foreground">{tx(" / service / month")}</span></p>
                <p className="mt-2 text-sm text-muted-foreground">{tx(d)}</p>
                <Link to={buyLink(`/app/billing?plan=${plan}`)}><Button className="mt-4 w-full h-auto min-h-10 whitespace-normal py-2 text-center leading-snug" variant={i === 0 ? "default" : "outline"}>{tx("Subscribe: scan UPI QR or pay online")}</Button></Link>
              </motion.div>
            ))}
          </div>
          <p className="mt-6 text-center text-xs text-muted-foreground">{tx("Indicative launch prices for design partners.")}</p>
        </div>
      </section>

      <section className="pb-24">
        <div className="mx-auto max-w-5xl px-5">
          <motion.div initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }}
            className="relative overflow-hidden rounded-3xl border bg-gradient-to-br from-navy-900 via-navy-800 to-violet-900/60 p-10 text-center text-white md:p-14">
            <div className="absolute inset-0 animate-gradient-x bg-[linear-gradient(110deg,transparent,rgba(91,140,255,0.15),transparent)] bg-[length:200%_100%]" />
            <h2 className="relative font-display text-3xl font-bold md:text-4xl">{tx("Try a full repair in two minutes")}</h2>
            <p className="relative mx-auto mt-3 max-w-xl text-slate-300">{tx("Load the ShopKart demo project, pick a seeded bug, and watch it get reproduced, fixed and verified.")}</p>
            <Link to={user ? "/app" : "/register"} className="relative mt-8 inline-block"><Button size="lg">{tx("Create your account")}<ArrowRight className="h-4 w-4" /></Button></Link>
          </motion.div>
        </div>
      </section>

      {reviews && reviews.count > 0 && (
        <section id="reviews" className="pb-24">
          <div className="mx-auto max-w-6xl px-5">
            <SectionTitle eyebrow="Customer reviews" title="Rated by real customers"
              text={`${reviews.average?.toFixed(1)} out of 5 from ${reviews.count} verified delivered fix${reviews.count > 1 ? "es" : ""}.`} />
            <div className="mt-12 grid gap-5 md:grid-cols-3">
              {reviews.reviews.map((r, i) => (
                <motion.div key={r.id} initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.06 }}>
                  <div className="depth-shadow h-full rounded-2xl border bg-card p-6">
                    <Stars value={r.rating} size="h-4 w-4" />
                    {r.comment && <p className="mt-3 text-sm leading-relaxed">“{r.comment}”</p>}
                    <p className="mt-4 text-xs text-muted-foreground"><b className="text-foreground">{r.name}</b> · {r.tier}{tx(" fix · verified delivery")}</p>
                  </div>
                </motion.div>
              ))}
            </div>
          </div>
        </section>
      )}

      <section id="contact" className="pb-16">
        <div className="mx-auto max-w-3xl px-5">
          <motion.div initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} className="rounded-2xl border bg-card p-8 text-center">
            <Mail className="mx-auto h-7 w-7 text-electric-400" />
            <h2 className="mt-3 font-display text-2xl font-bold">{tx("Have a question?")}</h2>
            <p className="mt-2 text-muted-foreground">{tx("If you have any query, contact")}</p>
            <p className="mt-1 font-display text-lg font-semibold">{tx("Shruti Kumari")}</p>
            <a href="mailto:shrutipanjiyar8@gmail.com" className="mt-1 inline-block text-primary hover:underline">{tx("shrutipanjiyar8@gmail.com")}</a>
            <div className="mt-5 flex flex-wrap justify-center gap-3">
              {wa && <a href={whatsappLink(wa)} target="_blank" rel="noreferrer"><Button className="bg-none bg-emerald-600 hover:bg-emerald-500"><WhatsAppIcon className="h-4 w-4" />{tx("Chat on WhatsApp")}</Button></a>}
              <Link to={user ? "/app?chat=1" : "/login?next=%2Fapp%3Fchat%3D1"}><Button variant="outline">{tx("Live chat with support")}</Button></Link>
            </div>
          </motion.div>
        </div>
      </section>

      <footer className="border-t py-10">
        <div className="mx-auto flex max-w-7xl flex-col items-center justify-between gap-4 px-5 text-sm text-muted-foreground md:flex-row">
          <Logo />
          <nav className="flex flex-wrap justify-center gap-4">
            <Link to="/privacy" className="hover:text-foreground">{tx("Privacy Policy")}</Link>
            <Link to="/terms" className="hover:text-foreground">{tx("Terms of Service")}</Link>
            <Link to="/refunds" className="hover:text-foreground">{tx("Refunds")}</Link>
          </nav>
          <p className="text-center">© {new Date().getFullYear()}{tx(" Fix Delivery · Verified software repair")}</p>
        </div>
      </footer>
    </div>
  );
}

interface PublicReviews { count: number; average: number | null; reviews: { id: number; rating: number; comment: string; name: string; tier: string }[] }

function SectionTitle({ eyebrow, title, text }: { eyebrow: string; title: string; text?: string }) {
  return (
    <motion.div initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} className="mx-auto max-w-2xl text-center">
      <p className="text-xs font-semibold uppercase tracking-[0.18em] text-electric-400">{tx(eyebrow)}</p>
      <h2 className="mt-3 font-display text-3xl font-bold md:text-4xl">{tx(title)}</h2>
      {text && <p className="mt-3 text-muted-foreground">{tx(text)}</p>}
    </motion.div>
  );
}
