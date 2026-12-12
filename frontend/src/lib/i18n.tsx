/**
 * English / Hindi language switch.
 * Strings are written in English in the code; t("English text") returns the Hindi version when Hindi is
 * selected (falls back to English for anything not translated). Shared UI primitives (Button, CardTitle,
 * Field, Tabs, PageHeader, EmptyState, StatCard ...) translate their text automatically.
 */
import { Children, createContext, isValidElement, useContext, useEffect, useState, type ReactNode } from "react";
import { HI } from "./hi";

export type Lang = "en" | "hi";
const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void }>({ lang: "en", setLang: () => {} });

let current: Lang = (() => {
  try { return (localStorage.getItem("fd-lang") as Lang) === "hi" ? "hi" : "en"; } catch { return "en"; }
})();

/** Translate one English string (also usable outside React, e.g. in toasts). */
export function t(text: string): string {
  if (current !== "hi" || !text) return text;
  const key = text.trim();
  const hit = HI[key];
  if (!hit) return text;
  const lead = text.match(/^\s*/)?.[0] ?? "";
  const trail = text.match(/\s*$/)?.[0] ?? "";
  return lead + hit + trail;
}

/** Translate plain-string children (keeps icons and other elements untouched). */
export function tr(node: ReactNode): ReactNode {
  if (current !== "hi") return node;
  if (typeof node === "string") return t(node);
  if (Array.isArray(node)) return Children.map(node, (c) => (typeof c === "string" ? t(c) : c));
  if (isValidElement(node)) return node;
  return node;
}

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(current);
  useEffect(() => {
    current = lang;
    document.documentElement.lang = lang;
    try { localStorage.setItem("fd-lang", lang); } catch { /* storage may be unavailable */ }
  }, [lang]);
  const setLang = (l: Lang) => { current = l; setLangState(l); };
  // key forces a re-render of the whole tree so every t() call picks up the new language
  return <Ctx.Provider value={{ lang, setLang }}><div key={lang} className="contents">{children}</div></Ctx.Provider>;
}

export function useLang() {
  const c = useContext(Ctx);
  return { ...c, t };
}

export function LangToggle({ className = "" }: { className?: string }) {
  const { lang, setLang } = useLang();
  return (
    <button type="button" onClick={() => setLang(lang === "en" ? "hi" : "en")}
      aria-label={lang === "en" ? "हिन्दी में देखें" : "View in English"} title={lang === "en" ? "हिन्दी" : "English"}
      className={"inline-flex h-9 items-center gap-1 rounded-md border border-border px-2 text-xs font-semibold transition hover:bg-muted/60 " + className}>
      <span className={lang === "en" ? "text-foreground" : "text-muted-foreground"}>EN</span>
      <span className="text-muted-foreground">/</span>
      <span className={lang === "hi" ? "text-foreground" : "text-muted-foreground"}>हिं</span>
    </button>
  );
}
