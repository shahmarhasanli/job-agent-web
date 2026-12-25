import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { api } from "../api";
import { useI18n, type Text } from "../i18n";
import { LegalLinks } from "../legal/Legal";
import { Button, LanguagePicker, Notice, useAction } from "../parts";

const GOOGLE_ERRORS: Record<string, Text> = {
  cancelled: "error_google_cancelled",
  failed: "error_google_failed",
  use_email: "error_google_use_email",
};

// Phones often reload the page while someone looks for the code in their mail app.
const PENDING = "signin-pending";
const CODE_LIFE = 10 * 60 * 1000;

function pendingEmail(): string {
  try {
    const { email, until } = JSON.parse(sessionStorage.getItem(PENDING) ?? "{}");
    return until > Date.now() ? String(email) : "";
  } catch {
    return "";
  }
}

export function SignIn({ onSignedIn, deleted }: { onSignedIn: () => Promise<void>; deleted: boolean }) {
  const { t } = useI18n();
  return (
    <div className="welcome">
      <header className="top">
        <span className="brand">{t("brand")}</span>
        <LanguagePicker />
      </header>
      <main>
        <section className="pitch">
          <h1>{t("welcome_title")}</h1>
          <p className="lead">{t("welcome_text")}</p>
          <ul>
            <li>{t("welcome_1")}</li>
            <li>{t("welcome_2")}</li>
            <li>{t("welcome_3")}</li>
          </ul>
        </section>
        <section className="card" aria-live="polite">
          {deleted && <Notice kind="good">{t("account_deleted")}</Notice>}
          <Form onSignedIn={onSignedIn} />
        </section>
      </main>
      <LegalLinks />
    </div>
  );
}

function Form({ onSignedIn }: { onSignedIn: () => Promise<void> }) {
  const { language, t } = useI18n();
  const [params, setParams] = useSearchParams();
  const [google, setGoogle] = useState(false);
  const [email, setEmail] = useState(pendingEmail);
  const [code, setCode] = useState("");
  const [sent, setSent] = useState<"no" | "yes" | "again">(email ? "yes" : "no");
  const { busy, error, setError, run } = useAction();
  const googleError = GOOGLE_ERRORS[params.get("signin") ?? ""];

  useEffect(() => {
    // Without an answer, signing in by email still works.
    api.options().then((o) => setGoogle(o.google), () => {});
  }, []);

  async function send(event?: FormEvent) {
    event?.preventDefault();
    setParams({}, { replace: true });
    setCode("");
    if (await run(() => api.sendCode(email.trim(), language))) {
      sessionStorage.setItem(PENDING, JSON.stringify({ email: email.trim(), until: Date.now() + CODE_LIFE }));
      setSent(sent === "no" ? "yes" : "again");
    }
  }

  async function check(value: string) {
    const right = await run(async () => {
      await api.checkCode(email.trim(), value, language);
      sessionStorage.removeItem(PENDING);
      await onSignedIn();
    });
    if (!right) setCode("");
  }

  function type(value: string) {
    const digits = value.replace(/\D/g, "").slice(0, 6);
    setCode(digits);
    if (digits.length === 6 && digits !== code) void check(digits);
  }

  if (sent !== "no") {
    return (
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (code.length === 6) void check(code);
        }}
      >
        <h2>{t("signin_code_title")}</h2>
        <p>{t("signin_code_text", { email: email.trim() })}</p>
        {sent === "again" && !error && <Notice kind="good">{t("signin_sent_again")}</Notice>}
        <label htmlFor="code">{t("signin_code")}</label>
        <input
          id="code"
          className="code"
          value={code}
          onChange={(e) => type(e.target.value)}
          inputMode="numeric"
          autoComplete="one-time-code"
          autoFocus
          readOnly={busy}
          aria-invalid={error === "error_wrong_code"}
        />
        {error && <Notice kind="error">{t(error)}</Notice>}
        <Button type="submit" disabled={code.length < 6} busy={busy && t("signin_checking")}>
          {t("signin_open")}
        </Button>
        <div className="row">
          <Button kind="quiet" onClick={() => send()} disabled={busy}>
            {t("signin_again")}
          </Button>
          <Button
            kind="quiet"
            disabled={busy}
            onClick={() => {
              sessionStorage.removeItem(PENDING);
              setSent("no");
              setError(null);
            }}
          >
            {t("signin_change")}
          </Button>
        </div>
      </form>
    );
  }

  return (
    <form onSubmit={send} noValidate>
      <h2>{t("signin_title")}</h2>
      <p>{t("signin_text")}</p>
      {googleError && <Notice kind="error">{t(googleError)}</Notice>}
      {google && (
        <>
          <a className="button outline" href="/api/auth/google/start">
            {t("signin_google")}
          </a>
          <p className="or">{t("signin_or")}</p>
        </>
      )}
      <label htmlFor="email">{t("signin_email")}</label>
      <input
        id="email"
        type="email"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        autoComplete="email"
        placeholder="name@example.com"
        aria-invalid={error === "error_invalid"}
      />
      {error && <Notice kind="error">{t(error)}</Notice>}
      <Button type="submit" disabled={!email.trim()} busy={busy && t("signin_sending")}>
        {t("signin_send")}
      </Button>
      <p className="hint">
        {t("signin_agree")} <Link to="/terms">{t("legal_terms")}</Link> · <Link to="/privacy">{t("legal_privacy")}</Link>
      </p>
    </form>
  );
}
