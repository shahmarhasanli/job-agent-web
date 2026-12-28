import { useState } from "react";
import { api, type Fact } from "../api";
import { Editor, InEnglish } from "../guide/CheckStep";
import { useI18n } from "../i18n";
import { Button } from "../parts";
import type { PartProps } from "./Application";

/** The lines whose English version the person hasn't seen yet, and those without one. Nothing for an English CV. */
export function EnglishLines({ state, busy, act }: PartProps) {
  const { t } = useI18n();
  const [editing, setEditing] = useState<string | null>(null);
  const toCheck = state.english_lines.filter((f) => f.english);
  const missing = state.english_lines.filter((f) => !f.english);

  const line = (fact: Fact) =>
    editing === fact.id ? (
      <Editor
        key={fact.id}
        fact={fact}
        english
        close={() => setEditing(null)}
        saved={async () => {
          await act(async () => {}); // loads the page's state again
          setEditing(null);
        }}
      />
    ) : (
      <div key={fact.id} className="line">
        <div>
          <strong>
            {[fact.kind !== "contact" && fact.label, fact.text || fact.organization].filter(Boolean).join(": ")}
          </strong>
          <InEnglish fact={fact} />
          {fact.check_numbers && <span className="hint">{t("app_english_numbers")}</span>}
        </div>
        <Button
          kind="link"
          aria-label={`${t("guide_edit")}: ${fact.text || fact.organization}`}
          onClick={() => setEditing(fact.id)}
        >
          {t("guide_edit")}
        </Button>
      </div>
    );

  return (
    <>
      {state.english === "working" && (
        <div className="working small" role="status">
          <span className="spinner" aria-hidden="true" />
          {t("app_english_working")}
        </div>
      )}
      {toCheck.length > 0 && (
        <section className="ask">
          <h2>{t("app_english")}</h2>
          <p>{t("app_english_text")}</p>
          <div>{toCheck.map(line)}</div>
          <Button
            busy={busy && t("loading")}
            disabled={editing !== null}
            onClick={() => act(() => api.confirmEnglish(toCheck.map((f) => f.id)))}
          >
            {t("check_ok")}
          </Button>
        </section>
      )}
      {missing.length > 0 && (
        <section className="ask">
          <h2>{t("app_english_missing")}</h2>
          <p>{t(state.english === "later" ? "app_english_later_text" : "app_english_missing_text")}</p>
          <div>{missing.map(line)}</div>
          <Button kind="quiet" disabled={busy || editing !== null} onClick={() => act(api.translateAgain)}>
            {t("error_retry")}
          </Button>
        </section>
      )}
    </>
  );
}
