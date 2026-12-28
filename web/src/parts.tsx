import { useEffect, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { errorText } from "./api";
import { LANGUAGES, useI18n, type Language, type Text } from "./i18n";

export function LanguagePicker({ onChange }: { onChange?: (language: Language) => void }) {
  const { language, setLanguage, t } = useI18n();
  return (
    <div className="languages" role="group" aria-label={t("language")}>
      {(Object.keys(LANGUAGES) as Language[]).map((key) => (
        <button
          key={key}
          type="button"
          lang={key}
          aria-pressed={key === language}
          onClick={() => {
            setLanguage(key);
            onChange?.(key);
          }}
        >
          {LANGUAGES[key]}
        </button>
      ))}
    </div>
  );
}

export function Button({
  kind = "main",
  busy,
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: "main" | "quiet" | "danger" | "link"; busy?: string | false }) {
  return (
    <button type="button" className={`button ${kind}`} {...rest} disabled={rest.disabled || !!busy}>
      {busy || children}
    </button>
  );
}

/** How often a page looks for news: `soon` while work is going on, `later` while it waits for the AI. */
export const POLL = { soon: 2000, later: 20_000 };

export function Notice({ kind, children }: { kind: "error" | "good"; children: ReactNode }) {
  return (
    <p className={`notice ${kind}`} role={kind === "error" ? "alert" : "status"}>
      {children}
    </p>
  );
}

export function Copy({ text, disabled }: { text: string; disabled?: boolean }) {
  const { t } = useI18n();
  const [state, setState] = useState<"copy" | "copied" | "copy_failed">("copy");
  useEffect(() => setState("copy"), [text]);
  return (
    <Button
      kind="quiet"
      disabled={disabled}
      onClick={() =>
        navigator.clipboard.writeText(text).then(
          () => setState("copied"),
          () => setState("copy_failed"),
        )
      }
    >
      <span role="status">{t(state)}</span>
    </Button>
  );
}

/** Runs one request at a time and keeps its error, ready to show. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Text | null>(null);
  async function run(work: () => Promise<unknown>): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    setError(null);
    try {
      await work();
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, setError, run };
}
