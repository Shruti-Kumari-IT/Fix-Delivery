import { t, tr } from "@/lib/i18n";
import { createPortal } from "react-dom";
/* shadcn/ui-style primitives (cva + tailwind-merge), animated with Framer Motion. */
import { cva, type VariantProps } from "class-variance-authority";
import { AnimatePresence, motion } from "framer-motion";
import { Loader2, X } from "lucide-react";
import { forwardRef, useEffect, type ButtonHTMLAttributes, type HTMLAttributes, type InputHTMLAttributes,
  type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { STATUS_META, TONE_CLASSES, type Tone } from "@/lib/status";
import type { JobStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

/* ---------------------------------------------------------------- Button */
const buttonVariants = cva(
  "relative inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-md text-sm font-medium transition-all " +
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background " +
    "disabled:pointer-events-none disabled:opacity-50 active:scale-[0.98] select-none",
  {
    variants: {
      variant: {
        default: "shine btn-3d bg-gradient-to-r from-electric-500 to-violet-600 text-white hover:-translate-y-0.5 hover:brightness-110",
        secondary: "bg-muted text-foreground hover:bg-muted/70 border border-border",
        outline: "border border-border bg-transparent hover:bg-muted/60",
        ghost: "hover:bg-muted/70",
        danger: "bg-rose-600 text-white hover:bg-rose-500 shadow-lg shadow-rose-600/20",
        success: "bg-emerald-600 text-white hover:bg-emerald-500 shadow-lg shadow-emerald-600/25",
        link: "text-primary underline-offset-4 hover:underline px-0",
      },
      size: { default: "h-10 px-4", sm: "h-8 px-3 text-xs", lg: "h-12 px-6 text-base", icon: "h-9 w-9" },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  loading?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(({ className, variant, size, loading, children, disabled, ...props }, ref) => (
  <button ref={ref} className={cn(buttonVariants({ variant, size }), className)} disabled={disabled || loading} {...props}>
    {loading && <Loader2 className="h-4 w-4 animate-spin" />}
    {tr(children)}
  </button>
));
Button.displayName = "Button";
export { buttonVariants };

/* ---------------------------------------------------------------- Card */
export function Card({ className, hover, ...props }: HTMLAttributes<HTMLDivElement> & { hover?: boolean }) {
  return (
    <div
      className={cn(
        "card-3d depth-shadow rounded-lg border bg-card/90 text-card-foreground backdrop-blur-sm",
        hover && "transition-all duration-300 hover:-translate-y-0.5 hover:shadow-xl hover:shadow-electric-500/5 hover:border-electric-500/30",
        className,
      )}
      {...props}
    />
  );
}
export const CardHeader = ({ className, ...p }: HTMLAttributes<HTMLDivElement>) => <div className={cn("flex flex-col gap-1 p-5 pb-3", className)} {...p} />;
export const CardTitle = ({ className, children, ...p }: HTMLAttributes<HTMLHeadingElement>) => <h3 className={cn("font-display text-base font-semibold", className)} {...p}>{tr(children)}</h3>;
export const CardDescription = ({ className, children, ...p }: HTMLAttributes<HTMLParagraphElement>) => <p className={cn("text-sm text-muted-foreground", className)} {...p}>{tr(children)}</p>;
export const CardContent = ({ className, ...p }: HTMLAttributes<HTMLDivElement>) => <div className={cn("p-5 pt-0", className)} {...p} />;

/* ---------------------------------------------------------------- Inputs */
export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(({ className, placeholder, ...props }, ref) => (
  <input ref={ref} placeholder={placeholder ? t(placeholder) : placeholder} className={cn(
    "flex h-10 w-full rounded-md border border-input bg-background/60 px-3 py-2 text-sm placeholder:text-muted-foreground/70 " +
      "transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:border-transparent disabled:opacity-50",
    className)} {...props} />
));
Input.displayName = "Input";

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(({ className, ...props }, ref) => (
  <textarea ref={ref} className={cn(
    "flex min-h-[90px] w-full rounded-md border border-input bg-background/60 px-3 py-2 text-sm placeholder:text-muted-foreground/70 " +
      "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:border-transparent",
    className)} {...props} />
));
Textarea.displayName = "Textarea";

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(({ className, children, ...props }, ref) => (
  <select ref={ref} className={cn(
    "flex h-10 w-full rounded-md border border-input bg-background/60 px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60",
    className)} {...props}>{children}</select>
));
Select.displayName = "Select";

export const Label = ({ className, ...p }: HTMLAttributes<HTMLLabelElement> & { htmlFor?: string }) => (
  <label className={cn("text-sm font-medium text-foreground/90", className)} {...p} />
);

export function Field({ label, hint, children, htmlFor }: { label: string; hint?: string; children: ReactNode; htmlFor?: string }) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={htmlFor}>{t(label)}</Label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{t(hint)}</p>}
    </div>
  );
}

/* ---------------------------------------------------------------- Badge */
export function Badge({ tone = "neutral", className, children, pulse }: { tone?: Tone; className?: string; children: ReactNode; pulse?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium", TONE_CLASSES[tone], className)}>
      {pulse && (
        <span className="relative flex h-1.5 w-1.5">
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-current opacity-60" />
          <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-current" />
        </span>
      )}
      {children}
    </span>
  );
}

export function StatusBadge({ status, className }: { status: JobStatus; className?: string }) {
  const m = STATUS_META[status] ?? STATUS_META.SUBMITTED;
  const Icon = m.icon;
  return (
    <motion.span key={status} initial={{ scale: 0.85, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 400, damping: 22 }}>
      <Badge tone={m.tone} pulse={m.tone === "processing"} className={className}>
        {m.tone !== "processing" && <Icon className="h-3 w-3" />}
        {t(m.label)}
      </Badge>
    </motion.span>
  );
}

export function SeverityBadge({ severity }: { severity: string }) {
  const tone: Tone = severity === "critical" ? "danger" : severity === "high" ? "warning" : severity === "medium" ? "info" : "neutral";
  return <Badge tone={tone} className="capitalize">{severity}</Badge>;
}

/* ---------------------------------------------------------------- Progress */
export function Progress({ value, className, tone = "primary" }: { value: number; className?: string; tone?: "primary" | "success" | "danger" }) {
  const color = tone === "success" ? "from-emerald-500 to-emerald-400" : tone === "danger" ? "from-rose-500 to-rose-400" : "from-electric-500 via-violet-500 to-electric-400";
  return (
    <div className={cn("relative h-2 w-full overflow-hidden rounded-full bg-muted", className)}>
      <motion.div className={cn("h-full rounded-full bg-gradient-to-r", color)} initial={{ width: 0 }}
        animate={{ width: `${Math.max(0, Math.min(100, value))}%` }} transition={{ duration: 0.8, ease: [0.22, 1, 0.36, 1] }} />
    </div>
  );
}

/* ---------------------------------------------------------------- Skeleton / states */
export function Skeleton({ className }: { className?: string }) {
  return (
    <div className={cn("relative overflow-hidden rounded-md bg-muted", className)}>
      <div className="absolute inset-0 -translate-x-full animate-shimmer bg-gradient-to-r from-transparent via-white/10 to-transparent" />
    </div>
  );
}

export function EmptyState({ icon: Icon, title, description, action }: { icon: any; title: string; description?: string; action?: ReactNode }) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="flex flex-col items-center justify-center rounded-lg border border-dashed p-10 text-center">
      <div className="relative mb-4">
        <div className="absolute inset-0 rounded-full bg-electric-500/20 blur-xl" />
        <div className="relative flex h-14 w-14 items-center justify-center rounded-2xl border bg-card"><Icon className="h-6 w-6 text-electric-400" /></div>
      </div>
      <h3 className="font-display text-lg font-semibold">{t(title)}</h3>
      {description && <p className="mt-1 max-w-sm text-sm text-muted-foreground">{t(description)}</p>}
      {action && <div className="mt-5">{action}</div>}
    </motion.div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-lg border border-rose-500/30 bg-rose-500/5 p-8 text-center">
      <p className="text-sm text-rose-600 dark:text-rose-300">{message}</p>
      {onRetry && <Button size="sm" variant="outline" onClick={onRetry}>Try again</Button>}
    </div>
  );
}

/* ---------------------------------------------------------------- Dialog */
export function Dialog({ open, onClose, title, description, children, className }: {
  open: boolean; onClose: () => void; title: string; description?: string; children: ReactNode; className?: string;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  // Portal to <body>: an animated (transformed) page must never capture the dialog's fixed positioning.
  return createPortal(
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto p-4 sm:items-center" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <div className="fixed inset-0 bg-navy-950/70 backdrop-blur-sm" onClick={onClose} />
          <motion.div role="dialog" aria-modal="true" aria-label={title}
            className={cn("relative my-auto w-full max-w-lg rounded-xl border bg-card p-6 shadow-2xl", className)}
            initial={{ opacity: 0, scale: 0.95, y: 12 }} animate={{ opacity: 1, scale: 1, y: 0 }} exit={{ opacity: 0, scale: 0.96, y: 8 }}
            transition={{ type: "spring", stiffness: 380, damping: 30 }}>
            <button onClick={onClose} className="absolute right-4 top-4 rounded-md p-1 text-muted-foreground hover:bg-muted" aria-label="Close"><X className="h-4 w-4" /></button>
            <h2 className="font-display text-lg font-semibold">{t(title)}</h2>
            {description && <p className="mt-1 text-sm text-muted-foreground">{t(description)}</p>}
            <div className="mt-5">{children}</div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  );
}

/* ---------------------------------------------------------------- Tabs */
export function Tabs<T extends string>({ tabs, value, onChange, className }: {
  tabs: { value: T; label: string; count?: number }[]; value: T; onChange: (v: T) => void; className?: string;
}) {
  return (
    <div className={cn("inline-flex flex-wrap gap-1 rounded-lg border bg-muted/40 p-1", className)}>
      {tabs.map((t) => (
        <button key={t.value} onClick={() => onChange(t.value)}
          className={cn("relative rounded-md px-3 py-1.5 text-sm font-medium transition-colors", value === t.value ? "text-foreground" : "text-muted-foreground hover:text-foreground")}>
          {value === t.value && <motion.span layoutId={`tab-${tabs.map((x) => x.value).join("")}`} className="absolute inset-0 rounded-md border bg-card shadow-sm" transition={{ type: "spring", stiffness: 500, damping: 35 }} />}
          <span className="relative flex items-center gap-1.5">{tr(t.label)}{t.count !== undefined && <span className="rounded-full bg-muted px-1.5 text-[10px]">{t.count}</span>}</span>
        </button>
      ))}
    </div>
  );
}

/* ---------------------------------------------------------------- Switch */
export function Switch({ checked, onChange, disabled }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} disabled={disabled} onClick={() => onChange(!checked)}
      className={cn("relative inline-flex h-6 w-11 items-center rounded-full transition-colors disabled:opacity-50", checked ? "bg-electric-500" : "bg-muted border")}>
      <motion.span layout transition={{ type: "spring", stiffness: 600, damping: 35 }} className={cn("inline-block h-5 w-5 rounded-full bg-white shadow", checked ? "ml-[22px]" : "ml-0.5")} />
    </button>
  );
}
