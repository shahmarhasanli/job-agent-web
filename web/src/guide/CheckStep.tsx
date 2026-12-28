import { useState, type FormEvent } from "react";
import { api, type English, type Fact } from "../api";
import { useI18n, type Text } from "../i18n";
import { Button, Notice, useAction } from "../parts";
import { Field, Title, type StepProps } from "./Guide";

const DATED = ["role", "project", "education"];

export function dates(fact: Fact): string {
  return [fact.start, fact.end].filter(Boolean).join(" – ");
}

/** The English version as one line. Dates only when they differ. */
function inEnglish({ english, kind, start, end }: Fact): string {
  if (!english) return "";
  const when = english.start !== start || english.end !== end ? [english.start, english.end].filter(Boolean) : [];
  const text = [kind !== "contact" && english.label, english.text].filter(Boolean).join(": ");
  return [text, when.join(" – ")].filter(Boolean).join(", ");
}

/** The line below the person's own words. */
export function InEnglish({ fact }: { fact: Fact }) {
  const { t } = useI18n();
  if (!fact.english) return null;
  return (
    <span className="english">
      {t("check_english")} <span lang="en">{inEnglish(fact)}</span>
    </span>
  );
}

export function CheckStep({ state, next, refresh, go }: StepProps) {
  const { t } = useI18n();
  const [editing, setEditing] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const { facts } = state;
  const name = facts.find((f) => f.kind === "contact" && f.label === "name");
  const headline = facts.find((f) => f.kind === "headline");
  const jobs = facts.filter((f) => f.kind === "role");
  const skills = facts.filter((f) => f.kind === "skills");
  const missing = facts.filter((f) => !f.in_cv);
  const translated = facts.filter((f) => f.english);
  const otherNumbers = translated.filter((f) => f.check_numbers && !f.english_ok);
  /** With an English version, people need to see every line before they confirm. */
  const unseen = translated.some((f) => !f.english_ok);
  const allMissing = missing.length === facts.length;

  /** `settles` is the question that saving answers. */
  const editor = (fact: Fact, settles?: string) => (
    <Editor
      key={fact.id}
      fact={fact}
      english={!!fact.english || (fact.kind !== "contact" && (translated.length > 0 || ["missing", "later"].includes(state.english)))}
      close={() => setEditing(null)}
      saved={async () => {
        if (settles) await api.settleUnclear(settles);
        await refresh();
        setEditing(null);
      }}
    />
  );
  /** One line with its edit button, or the editor in its place. `where` keeps two copies of a fact apart. */
  const line = (fact: Fact, where: string) =>
    editing === where + fact.id ? (
      editor(fact)
    ) : (
      <div className="line">
        <div>
          <strong>{fact.text || fact.organization}</strong>
          {(fact.organization || dates(fact)) && (
            <span>{[fact.text && fact.organization, dates(fact)].filter(Boolean).join(", ")}</span>
          )}
          <InEnglish fact={fact} />
        </div>
        <Button
          kind="link"
          aria-label={`${t("guide_edit")}: ${fact.text || fact.organization}`}
          onClick={() => setEditing(where + fact.id)}
        >
          {t("guide_edit")}
        </Button>
      </div>
    );

  return (
    <>
      <Title title="check_title">{t("check_text")}</Title>

      {state.unclear.length > 0 && (
        <section className="ask">
          <h2>{t("check_unclear")}</h2>
          {state.unclear.map((item) => {
            const fact = facts.find((f) => f.id === item.fact_id);
            return (
              <div key={item.id} className="question">
                <p>{item.question}</p>
                {fact && editing === `ask${item.id}` ? (
                  editor(fact, item.id)
                ) : (
                  <div className="row">
                    <Button
                      kind="quiet"
                      disabled={busy}
                      onClick={() =>
                        run(async () => {
                          await api.settleUnclear(item.id);
                          await refresh();
                        })
                      }
                    >
                      {t("check_unclear_ok")}
                    </Button>
                    {fact && (
                      <Button kind="quiet" onClick={() => setEditing(`ask${item.id}`)}>
                        {t("check_unclear_fix")}
                      </Button>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </section>
      )}

      {missing.length > 0 && (
        <section className="ask">
          <h2>{t("check_missing")}</h2>
          <p>{t(allMissing ? "check_missing_all" : "check_missing_text")}</p>
          {!allMissing && missing.map((f) => <div key={f.id}>{line(f, "missing")}</div>)}
        </section>
      )}

      {state.english === "working" && (
        <div className="working small" role="status">
          <span className="spinner" aria-hidden="true" />
          {t("check_english_working")}
        </div>
      )}
      {(state.english === "missing" || state.english === "later") && (
        <section className="ask">
          <h2>{t("check_english_missing")}</h2>
          <p>{t(`check_english_${state.english}_text`)}</p>
          <div className="row">
            <Button
              kind="quiet"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await api.translateAgain();
                  await refresh();
                })
              }
            >
              {t("error_retry")}
            </Button>
          </div>
        </section>
      )}
      {otherNumbers.length > 0 && (
        <section className="ask">
          <h2>{t("check_numbers")}</h2>
          <p>{t("check_numbers_text")}</p>
          {otherNumbers.map((f) => (
            <div key={f.id}>{line(f, "numbers")}</div>
          ))}
        </section>
      )}
      {unseen && (
        <p>
          <strong>{t("check_english_title")}</strong> {t("check_english_text")}
        </p>
      )}

      <section className="profile">
        {(name || headline) && (
          <div>
            {name && <h2>{name.text}</h2>}
            {headline && <p>{headline.text}</p>}
            {headline && <InEnglish fact={headline} />}
          </div>
        )}
        {jobs.length > 0 && (
          <div>
            <h3>{t("check_jobs")}</h3>
            {jobs.map((f) => (
              <div key={f.id}>{line(f, "job")}</div>
            ))}
          </div>
        )}
        {skills.length > 0 && (
          <div>
            <h3>{t("check_skills")}</h3>
            {skills.map((f) => (
              <p key={f.id}>
                {f.label && <strong>{f.label}: </strong>}
                {f.text}
                <InEnglish fact={f} />
              </p>
            ))}
          </div>
        )}
        <details open={unseen || undefined}>
          <summary>{t("check_all")}</summary>
          {facts.map((f) => (
            <div key={f.id} className={f.parent_id ? "child" : ""}>
              <span className="hint">{f.label && f.kind !== "contact" ? f.label : t(`kind_${f.kind}` as Text)}</span>
              {line(f, "all")}
            </div>
          ))}
        </details>
      </section>

      {error && <Notice kind="error">{t(error)}</Notice>}
      <div className="row">
        <Button
          busy={busy && t("loading")}
          onClick={() =>
            run(async () => {
              await api.confirm(translated.map((f) => f.id));
              await next();
            })
          }
        >
          {t("check_ok")}
        </Button>
        <Button kind="quiet" disabled={busy} onClick={() => go("cv")}>
          {t("check_other")}
        </Button>
      </div>
    </>
  );
}

type EditorProps = { fact: Fact; english: boolean; close: () => void; saved: () => Promise<void> };

/** With `english`, the English version can be changed or typed too. */
export function Editor({ fact, english, close, saved }: EditorProps) {
  const { t } = useI18n();
  const [change, setChange] = useState({
    text: fact.text,
    organization: fact.organization,
    start: fact.start,
    end: fact.end,
  });
  const before: English = fact.english ?? { text: "", label: "", start: "", end: "" };
  const [translation, setTranslation] = useState(before);
  const inEnglish = (key: keyof English, label: Text) => (
    <Field label={t("fact_in_english", { field: t(label) })}>
      {(ids) =>
        key === "text" && fact.text.length > 80 ? (
          <textarea
            {...ids}
            lang="en"
            rows={4}
            value={translation.text}
            maxLength={4000}
            onChange={(e) => setTranslation({ ...translation, text: e.target.value })}
          />
        ) : (
          <input
            {...ids}
            lang="en"
            value={translation[key]}
            maxLength={{ text: 4000, label: 200, start: 40, end: 40 }[key]}
            onChange={(e) => setTranslation({ ...translation, [key]: e.target.value })}
          />
        )
      }
    </Field>
  );
  const { busy, error, run } = useAction();
  const input = (key: "organization" | "start" | "end", label: Text) => (
    <Field label={t(label)}>
      {(ids) => (
        <input
          {...ids}
          value={change[key]}
          maxLength={key === "organization" ? 300 : 40}
          onChange={(e) => setChange({ ...change, [key]: e.target.value })}
        />
      )}
    </Field>
  );
  return (
    <form
      className="editor"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        void run(async () => {
          await api.changeFact(fact.id, change);
          // Their own English version comes last, because a changed line loses the old one.
          const typed = (Object.keys(before) as (keyof English)[]).some((key) => translation[key] !== before[key]);
          if (typed && translation.text.trim()) await api.changeEnglish(fact.id, translation);
          await saved();
        });
      }}
    >
      <Field label={t(fact.kind === "role" ? "fact_role" : "fact_text")}>
        {(ids) =>
          fact.text.length > 80 ? (
            <textarea
              {...ids}
              autoFocus
              rows={4}
              value={change.text}
              onChange={(e) => setChange({ ...change, text: e.target.value })}
            />
          ) : (
            <input
              {...ids}
              autoFocus
              value={change.text}
              onChange={(e) => setChange({ ...change, text: e.target.value })}
            />
          )
        }
      </Field>
      {DATED.includes(fact.kind) && (
        <>
          {input("organization", "fact_organization")}
          <div className="pair">
            {input("start", "fact_start")}
            {input("end", "fact_end")}
          </div>
        </>
      )}
      {english && (
        <>
          {inEnglish("text", fact.kind === "role" ? "fact_role" : "fact_text")}
          {fact.label && fact.kind !== "contact" && inEnglish("label", "fact_label")}
          {(fact.start || fact.end) && (
            <div className="pair">
              {fact.start && inEnglish("start", "fact_start")}
              {fact.end && inEnglish("end", "fact_end")}
            </div>
          )}
        </>
      )}
      {error && <Notice kind="error">{t(error)}</Notice>}
      <div className="row">
        <Button type="submit" disabled={!change.text.trim()} busy={busy && t("loading")}>
          {t("guide_save")}
        </Button>
        <Button kind="quiet" disabled={busy} onClick={close}>
          {t("cancel")}
        </Button>
        <Button
          kind="link"
          disabled={busy}
          onClick={() =>
            run(async () => {
              await api.deleteFact(fact.id);
              await saved();
            })
          }
        >
          {t("guide_remove")}
        </Button>
      </div>
    </form>
  );
}
