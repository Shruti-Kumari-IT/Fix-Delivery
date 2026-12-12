import { t as tx } from "@/lib/i18n";
import { motion } from "framer-motion";
import { Star } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { Button, Card, CardContent, Switch } from "./ui";

interface R { eligible: boolean; review: { rating: number; comment: string; name: string } | null }

export function Stars({ value, onChange, size = "h-6 w-6" }: { value: number; onChange?: (v: number) => void; size?: string }) {
  const [hover, setHover] = useState(0);
  return (
    <div className="flex gap-1" onMouseLeave={() => setHover(0)} role={onChange ? "radiogroup" : undefined} aria-label="Rating">
      {[1, 2, 3, 4, 5].map((n) => (
        <motion.button key={n} type="button" disabled={!onChange} whileHover={onChange ? { scale: 1.25, rotate: -8, y: -2 } : undefined}
          whileTap={onChange ? { scale: 0.9 } : undefined} onMouseEnter={() => onChange && setHover(n)} onClick={() => onChange?.(n)}
          aria-label={`${n} star${n > 1 ? "s" : ""}`} className={cn(!onChange && "cursor-default")}>
          <Star className={cn(size, "drop-shadow-[0_3px_6px_rgba(251,191,36,0.45)] transition-colors",
            n <= (hover || value) ? "fill-amber-400 text-amber-400" : "text-muted-foreground/40")} />
        </motion.button>
      ))}
    </div>
  );
}

/** Lets the customer rate a delivered (approved + paid) fix. Shown publicly on the home page. */
export default function ReviewCard({ jobId }: { jobId: string }) {
  const { data, reload } = useApi<R>(`/api/jobs/${jobId}/review`);
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState("");
  const [showName, setShowName] = useState(true);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  useEffect(() => { if (data?.review) { setRating(data.review.rating); setComment(data.review.comment); } }, [data?.review]);
  if (!data?.eligible) return null;
  const done = !!data.review && !editing;
  const save = async () => {
    setBusy(true);
    try {
      await api.post(`/api/jobs/${jobId}/review`, { rating, comment, show_name: showName });
      toast.success("Thank you for your review!");
      setEditing(false);
      await reload();
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };
  return (
    <motion.div initial={{ opacity: 0, y: 10, rotateX: 12 }} animate={{ opacity: 1, y: 0, rotateX: 0 }} style={{ transformPerspective: 900 }}>
      <Card className="mb-6 border-amber-400/30">
        <CardContent className="pt-5">
          {done ? (
            <div className="flex flex-wrap items-center gap-3">
              <Stars value={data.review!.rating} size="h-5 w-5" />
              <p className="flex-1 text-sm">{data.review!.comment || "Thanks for rating this fix!"}</p>
              <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>{tx("Edit review")}</Button>
            </div>
          ) : (
            <div className="space-y-3">
              <div><p className="font-display font-semibold">{tx("How was this fix?")}</p><p className="text-sm text-muted-foreground">{tx("Your rating helps other customers. It appears on our home page.")}</p></div>
              <Stars value={rating} onChange={setRating} />
              <textarea value={comment} onChange={(e) => setComment(e.target.value.slice(0, 1000))} rows={3} placeholder="What went well? (optional)"
                className="w-full rounded-lg border bg-background/70 px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-ring" aria-label="Review comment" />
              <div className="flex flex-wrap items-center gap-3">
                <label className="flex items-center gap-2 text-sm text-muted-foreground"><Switch checked={showName} onChange={setShowName} />{tx("Show my first name")}</label>
                <Button className="ml-auto" disabled={!rating} loading={busy} onClick={save}><Star className="h-4 w-4" />{tx("Submit review")}</Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </motion.div>
  );
}
