import { t } from "@/lib/i18n";
import { animate, motion, useInView, useMotionValue, useReducedMotion, useTransform } from "framer-motion";
import { Check, Copy } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/utils";
import { Tilt } from "./Tilt";

export function Logo({ className, compact }: { className?: string; compact?: boolean }) {
  return (
    <Link to="/" className={cn("group flex items-center gap-2.5", className)}>
      <div className="relative flex h-9 w-9 items-center justify-center rounded-xl bg-navy-900 ring-1 ring-white/10">
        <div className="absolute inset-0 rounded-xl bg-gradient-to-br from-electric-500/40 to-violet-600/40 opacity-0 blur-md transition-opacity group-hover:opacity-100" />
        <svg viewBox="0 0 64 64" className="relative h-6 w-6">
          <defs>
            <linearGradient id="lg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#5b8cff" /><stop offset="1" stopColor="#8b5cf6" /></linearGradient>
          </defs>
          <path d="M18 14h22l-7 10h12L22 50l6-16H18z" fill="url(#lg)" />
        </svg>
      </div>
      {!compact && (
        <span className="font-display text-[17px] font-bold tracking-tight">
          Fix<span className="text-gradient">Delivery</span>
        </span>
      )}
    </Link>
  );
}

export function AnimatedNumber({ value, decimals = 0, suffix = "", className }: { value: number; decimals?: number; suffix?: string; className?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true });
  const reduce = useReducedMotion();
  const mv = useMotionValue(0);
  const text = useTransform(mv, (v) => v.toFixed(decimals) + suffix);
  useEffect(() => {
    if (!inView) return;
    if (reduce) {
      mv.set(value);
      return;
    }
    const c = animate(mv, value, { duration: 1.2, ease: [0.22, 1, 0.36, 1] });
    return () => c.stop();
  }, [inView, value, mv, reduce]);
  return <motion.span ref={ref} className={className}>{text}</motion.span>;
}

export function PageHeader({ title, description, actions, eyebrow }: { title: string; description?: string; actions?: ReactNode; eyebrow?: string }) {
  return (
    <div className="mb-6 flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
      <div className="flex items-start gap-4">
        <div aria-hidden className="mt-1 hidden shrink-0 [perspective:400px] sm:block"><div className="cube"><span /><span /><span /><span /><span /><span /></div></div>
        <div>
          {eyebrow && <p className="mb-1 text-xs font-semibold uppercase tracking-[0.18em] text-electric-400">{t(eyebrow)}</p>}
          <motion.h1 initial={{ opacity: 0, y: 6, rotateX: 30 }} animate={{ opacity: 1, y: 0, rotateX: 0 }} transition={{ duration: 0.5 }}
            className="text-3d text-2xl font-bold md:text-3xl">{t(title)}</motion.h1>
          {description && <p className="mt-1 max-w-2xl text-sm text-muted-foreground">{t(description)}</p>}
        </div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function PageTransition({ children }: { children: ReactNode }) {
  return (
    <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}>
      {children}
    </motion.div>
  );
}

export const stagger = { hidden: {}, show: { transition: { staggerChildren: 0.06 } } };
export const fadeUp = { hidden: { opacity: 0, y: 14 }, show: { opacity: 1, y: 0, transition: { duration: 0.45, ease: [0.22, 1, 0.36, 1] } } };

export function CopyButton({ text, className }: { text: string; className?: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      onClick={() => {
        void navigator.clipboard?.writeText(text);
        setDone(true);
        setTimeout(() => setDone(false), 1500);
      }}
      className={cn("rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground", className)}
      aria-label="Copy">
      {done ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
    </button>
  );
}

export function CodeBlock({ code, title, maxHeight = 360 }: { code: string; title?: string; maxHeight?: number }) {
  return (
    <div className="overflow-hidden rounded-lg border bg-navy-950/90 text-slate-200">
      {title && (
        <div className="flex items-center justify-between border-b border-white/10 px-3 py-1.5 text-xs text-slate-400">
          <span className="font-mono">{title}</span>
          <CopyButton text={code} />
        </div>
      )}
      <pre className="code-block scrollbar-thin overflow-auto p-3" style={{ maxHeight }}>{code}</pre>
    </div>
  );
}

/** Side-by-side-capable unified diff viewer with animated changed lines. */
export function DiffViewer({ diff, path, animateLines = true }: { diff: string; path: string; animateLines?: boolean }) {
  const lines = useMemo(() => diff.split("\n").filter((l) => !l.startsWith("---") && !l.startsWith("+++")), [diff]);
  const reduce = useReducedMotion();
  let oldNo = 0;
  let newNo = 0;
  return (
    <div className="overflow-hidden rounded-lg border bg-navy-950 text-slate-200">
      <div className="flex items-center justify-between border-b border-white/10 bg-white/[0.03] px-3 py-2 text-xs">
        <span className="font-mono text-slate-300">{path}</span>
        <div className="flex items-center gap-3">
          <span className="text-emerald-400">+{lines.filter((l) => l.startsWith("+")).length}</span>
          <span className="text-rose-400">-{lines.filter((l) => l.startsWith("-")).length}</span>
          <CopyButton text={diff} />
        </div>
      </div>
      <div className="scrollbar-thin max-h-[420px] overflow-auto py-1">
        {lines.map((l, i) => {
          if (l.startsWith("@@")) {
            const m = /@@ -(\d+)(?:,\d+)? \+(\d+)/.exec(l);
            if (m) { oldNo = +m[1] - 1; newNo = +m[2] - 1; }
            return <div key={i} className="bg-electric-500/10 px-3 py-0.5 font-mono text-[11.5px] text-electric-300">{l}</div>;
          }
          const add = l.startsWith("+");
          const del = l.startsWith("-");
          if (!add) oldNo++;
          if (!del) newNo++;
          const changed = add || del;
          return (
            <motion.div key={i}
              initial={animateLines && changed && !reduce ? { opacity: 0, x: add ? 8 : -8 } : false}
              animate={{ opacity: 1, x: 0 }} transition={{ delay: Math.min(i * 0.025, 0.8) }}
              className={cn("grid grid-cols-[3rem_3rem_1fr] font-mono text-[12.5px] leading-6",
                add && "bg-emerald-500/12 border-l-2 border-emerald-400", del && "bg-rose-500/12 border-l-2 border-rose-400", !changed && "border-l-2 border-transparent")}>
              <span className="select-none pr-2 text-right text-slate-600">{add ? "" : oldNo}</span>
              <span className="select-none pr-2 text-right text-slate-600">{del ? "" : newNo}</span>
              <span className={cn("whitespace-pre pr-4", add && "text-emerald-200", del && "text-rose-200")}>
                <span className="select-none text-slate-500">{add ? "+ " : del ? "- " : "  "}</span>{l.slice(1)}
              </span>
            </motion.div>
          );
        })}
      </div>
    </div>
  );
}

export function StatCard({ label, value, icon: Icon, suffix, decimals, tone = "electric", hint }: {
  label: string; value: number | null; icon: any; suffix?: string; decimals?: number; tone?: "electric" | "violet" | "emerald" | "amber" | "rose"; hint?: string;
}) {
  const tones = {
    electric: "from-electric-500/20 text-electric-400", violet: "from-violet-500/20 text-violet-400",
    emerald: "from-emerald-500/20 text-emerald-400", amber: "from-amber-500/20 text-amber-400", rose: "from-rose-500/20 text-rose-400",
  };
  return (
    <motion.div variants={fadeUp}><Tilt max={12} depth={24}><div className="depth-shadow group relative h-full overflow-hidden rounded-lg border bg-card/90 p-5 backdrop-blur">
      <div className={cn("absolute -right-8 -top-8 h-28 w-28 rounded-full bg-gradient-to-br to-transparent blur-2xl transition-opacity group-hover:opacity-100 opacity-60", tones[tone])} />
      <div className="relative flex items-start justify-between">
        <div>
          <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">{t(label)}</p>
          <p className="mt-2 font-display text-3xl font-bold">
            {value === null ? <span className="text-muted-foreground">-</span> : <AnimatedNumber value={value} decimals={decimals} suffix={suffix} />}
          </p>
          {hint && <p className="mt-1 text-xs text-muted-foreground">{t(hint)}</p>}
        </div>
        <div style={{ transform: "translateZ(30px)" }} className={cn("rounded-lg border bg-background/50 p-2 shadow-lg", tones[tone].split(" ")[1])}><Icon className="h-4 w-4" /></div>
      </div>
    </div></Tilt></motion.div>
  );
}
