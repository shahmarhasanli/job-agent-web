import { useState, type FormEvent } from "react";
import { api, type Fact } from "../api";
import { useI18n, type Text } from "../i18n";
import { Button, Notice, useAction } from "../parts";
import { Field, Title, type StepProps } from "./Guide";

const DATED = ["role", "project", "education"];

export function dates(fact: Fact): string {
  return [fact.start, fact.end].filter(Boolean).join(" – ");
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
  const allMissing = missing.length === facts.length;

  /** `settles` is the question that saving answers. */
  const editor = (fact: Fact, settles?: string) => (
    <Editor
      key={fact.id}
      fact={fact}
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

      <section className="profile">
        {(name || headline) && (
          <div>
            {name && <h2>{name.text}</h2>}
            {headline && <p>{headline.text}</p>}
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
              </p>
            ))}
          </div>
        )}
        <details>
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
              await api.confirm();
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

function Editor({ fact, close, saved }: { fact: Fact; close: () => void; saved: () => Promise<void> }) {
  const { t } = useI18n();
  const [change, setChange] = useState({
    text: fact.text,
    organization: fact.organization,
    start: fact.start,
    end: fact.end,
  });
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
