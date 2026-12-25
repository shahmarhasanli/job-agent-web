import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { az } from "./texts/az";
import { en } from "./texts/en";

export type Text = keyof typeof en;

export const TEXTS = { en, az };
export type Language = keyof typeof TEXTS;
export const LANGUAGES: Record<Language, string> = { en: "English", az: "Azərbaycanca" };

const KEY = "language";

function firstLanguage(): Language {
  const saved = localStorage.getItem(KEY);
  if (saved && saved in TEXTS) return saved as Language;
  return navigator.language.toLowerCase().startsWith("az") ? "az" : "en";
}

type I18n = {
  language: Language;
  setLanguage: (language: Language) => void;
  t: (key: Text, values?: Record<string, string>) => string;
};
const Context = createContext<I18n | null>(null);

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState(firstLanguage);
  useEffect(() => {
    localStorage.setItem(KEY, language);
    document.documentElement.lang = language;
  }, [language]);
  const value = useMemo<I18n>(
    () => ({
      language,
      setLanguage,
      t: (key, values = {}) => TEXTS[language][key].replace(/\{(\w+)\}/g, (all, name) => values[name] ?? all),
    }),
    [language],
  );
  return <Context value={value}>{children}</Context>;
}

export function useI18n(): I18n {
  const value = useContext(Context);
  if (!value) throw new Error("useI18n needs a LanguageProvider");
  return value;
}
