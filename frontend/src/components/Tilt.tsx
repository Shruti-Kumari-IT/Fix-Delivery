import { motion, useMotionTemplate, useMotionValue, useReducedMotion, useSpring, useTransform } from "framer-motion";
import { useEffect, useRef, type ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * 3D tilt card: rotates toward the pointer in perspective, lifts its content in Z and shows a moving glare.
 */
export function Tilt({ children, className, max = 10, glare = true, depth = 30 }: {
  children: ReactNode; className?: string; max?: number; glare?: boolean; depth?: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const reduce = useReducedMotion();
  const px = useMotionValue(0.5);
  const py = useMotionValue(0.5);
  const rx = useSpring(useTransform(py, [0, 1], [max, -max]), { stiffness: 220, damping: 20 });
  const ry = useSpring(useTransform(px, [0, 1], [-max, max]), { stiffness: 220, damping: 20 });
  const gx = useTransform(px, [0, 1], ["0%", "100%"]);
  const gy = useTransform(py, [0, 1], ["0%", "100%"]);
  const glareBg = useMotionTemplate`radial-gradient(420px circle at ${gx} ${gy}, rgba(143,177,255,0.22), transparent 45%)`;

  const onMove = (e: React.PointerEvent) => {
    const r = ref.current?.getBoundingClientRect();
    if (!r) return;
    px.set((e.clientX - r.left) / r.width);
    py.set((e.clientY - r.top) / r.height);
  };
  const reset = () => { px.set(0.5); py.set(0.5); };
  if (reduce) return <div className={className}>{children}</div>;
  return (
    <div data-tilt style={{ perspective: 1000 }} className={cn("h-full", className)}>
      <motion.div ref={ref} onPointerMove={onMove} onPointerLeave={reset}
        style={{ rotateX: rx, rotateY: ry, transformStyle: "preserve-3d" }} className="relative h-full will-change-transform">
        <div style={{ transform: `translateZ(${depth}px)`, transformStyle: "preserve-3d" }} className="h-full">{children}</div>
        {glare && <motion.div aria-hidden className="pointer-events-none absolute inset-0 rounded-[inherit]" style={{ background: glareBg, transform: `translateZ(${depth + 1}px)` }} />}
      </motion.div>
    </div>
  );
}

/** Soft spotlight that follows the cursor across the whole app background. */
export function CursorSpotlight() {
  const x = useMotionValue(-500);
  const y = useMotionValue(-500);
  const bg = useMotionTemplate`radial-gradient(600px circle at ${x}px ${y}px, rgba(47,107,255,0.09), transparent 40%)`;
  useEffect(() => {
    const h = (e: PointerEvent) => { x.set(e.clientX); y.set(e.clientY); };
    window.addEventListener("pointermove", h, { passive: true });
    return () => window.removeEventListener("pointermove", h);
  }, [x, y]);
  return <motion.div aria-hidden className="pointer-events-none fixed inset-0 z-0" style={{ background: bg }} />;
}

/** Perspective grid floor + aurora blobs used as the app's animated 3D backdrop. */
export function Backdrop3D() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 z-0 overflow-hidden [transform:translateZ(0)]">
      <div className="aurora absolute -top-1/3 left-1/4 h-[60vh] w-[60vw] rounded-full bg-electric-500/15 blur-3xl" />
      <div className="aurora aurora-delay absolute top-1/3 -right-20 h-[50vh] w-[45vw] rounded-full bg-violet-600/15 blur-3xl" />
      <div className="grid-floor absolute inset-x-[-50%] bottom-[-40%] h-[90vh]" />
    </div>
  );
}

/**
 * Dashboard-wide 3D: every Card (.card-3d) tilts toward the mouse with a moving light reflection.
 * Large cards tilt less so tables and forms stay readable. Disabled for touch and reduced motion.
 */
export function useCardTilt() {
  useEffect(() => {
    document.body.classList.add("app-3d");
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return () => document.body.classList.remove("app-3d");
    let current: HTMLElement | null = null;
    let frame = 0;
    const clear = (el: HTMLElement | null) => {
      if (!el) return;
      el.classList.remove("is-tilting");
      el.style.removeProperty("--rx");
      el.style.removeProperty("--ry");
    };
    const onMove = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      const card = (e.target as Element | null)?.closest?.(".card-3d") as HTMLElement | null;
      const el = card && !card.closest("[data-tilt]") ? card : null;
      if (el !== current) { clear(current); current = el; }
      if (!el) return;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const r = el.getBoundingClientRect();
        const px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height;
        const max = Math.min(5, 900 / Math.max(r.width, r.height, 1));
        el.classList.add("is-tilting");
        el.style.setProperty("--rx", `${((0.5 - py) * 2 * max).toFixed(2)}deg`);
        el.style.setProperty("--ry", `${((px - 0.5) * 2 * max).toFixed(2)}deg`);
        el.style.setProperty("--mx", `${(px * 100).toFixed(1)}%`);
        el.style.setProperty("--my", `${(py * 100).toFixed(1)}%`);
      });
    };
    const onLeave = () => { clear(current); current = null; };
    document.addEventListener("pointermove", onMove, { passive: true });
    document.addEventListener("pointerleave", onLeave);
    return () => {
      document.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerleave", onLeave);
      cancelAnimationFrame(frame);
      clear(current);
      document.body.classList.remove("app-3d");
    };
  }, []);
}
