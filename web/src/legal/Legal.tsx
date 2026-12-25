import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { api, type Site } from "../api";
import { useI18n, type Language } from "../i18n";
import { LanguagePicker, Notice } from "../parts";
import { az } from "./az";
import { en } from "./en";

/** A title, then its paragraphs. */
type Section = [string, ...string[]];
export type LegalName = "privacy" | "terms" | "ai";
export type Documents = Record<LegalName, Section[]>;
export const DOCUMENTS: Record<Language, Documents> = { en, az };
const NAMES: LegalName[] = ["privacy", "terms", "ai"];

/** Which legal page an address belongs to. They open without signing in. */
export const legalName = (path: string) => NAMES.find((name) => path.replace(/\/$/, "") === `/${name}`);

export function LegalLinks() {
  const { t } = useI18n();
  return (
    <footer className="legal-links">
      {NAMES.map((name) => (
        <Link key={name} to={`/${name}`}>
          {t(`legal_${name}`)}
        </Link>
      ))}
    </footer>
  );
}

export function LegalPage({ name }: { name: LegalName }) {
  const { t, language } = useI18n();
  const [site, setSite] = useState<Site>();
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    // Without an answer the text still shows, with the gaps marked.
    api.site().then(setSite, () => undefined);
  }, []);
  useEffect(() => {
    window.scrollTo(0, 0);
    title.current?.focus();
  }, [name]);
  const known = site as Record<string, string | null> | undefined;
  const fill = (text: string) => text.replace(/\{(\w+)\}/g, (_, key: string) => known?.[key] || `[${t("legal_missing")}]`);

  return (
    <div className="shell">
      <header className="top">
        <Link className="brand" to="/">
          {t("brand")}
        </Link>
        <LanguagePicker />
      </header>
      <main className="page legal">
        <h1 ref={title} tabIndex={-1}>
          {t(`legal_${name}`)}
        </h1>
        {site && !site.reviewed_on && <Notice kind="error">{t("legal_draft")}</Notice>}
        {site?.reviewed_on && (
          <p className="hint">
            {t("legal_date", { date: new Date(site.reviewed_on).toLocaleDateString(language) })}
          </p>
        )}
        {DOCUMENTS[language][name].map(([heading, ...paragraphs]) => (
          <section key={heading} className="plain">
            <h2>{heading}</h2>
            {paragraphs.map((text) => (
              <p key={text}>{fill(text)}</p>
            ))}
          </section>
        ))}
        <Link to="/">{t("legal_back")}</Link>
      </main>
      <LegalLinks />
    </div>
  );
}
