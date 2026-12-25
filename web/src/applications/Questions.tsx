import { useId, useState } from "react";
import { api, type FormQuestion } from "../api";
import { useI18n } from "../i18n";
import { Button, Copy } from "../parts";
import type { PartProps } from "./Application";
import { TextBox } from "./TextBox";

const MANY = 8; // options that still fit as buttons

export function Questions({ state, unseen, act }: PartProps) {
  const { t } = useI18n();
  const id = useId();
  const [pasted, setPasted] = useState("");
  const mine = state.questions.filter((q) => !q.personal);
  const personal = state.questions.filter((q) => q.personal);
  const open = mine.filter((q) => q.values.length === 0).length;
  const working = state.working === "answers";

  return (
    <section className="part">
      <h2>{t("app_questions")}</h2>
      <p>{t(mine.length > 0 ? "app_questions_text" : "app_questions_none")}</p>
      {mine.map((q) => (
        <Question
          key={q.key}
          question={q}
          disabled={working}
          unseen={unseen}
          save={(values, remember) => void act(() => api.saveFormAnswer(state.job.id, q.key, values, remember))}
        />
      ))}
      {open > 0 && (
        <Button
          kind="quiet"
         
          busy={working && t("app_answering")}
          onClick={() => act(() => api.answerWithAi(state.job.id))}
        >
          {t("app_answer")}
        </Button>
      )}
      {personal.length > 0 && (
        <div>
          <h3>{t("app_personal")}</h3>
          <ul>
            {personal.map((q) => (
              <li key={q.key}>{q.label}</li>
            ))}
          </ul>
        </div>
      )}
      <details open={mine.length === 0 || undefined}>
        <summary>{t("app_paste")}</summary>
        <div className="stack">
          <div className="field">
            <label htmlFor={id}>{t("app_paste_label")}</label>
            <textarea id={id} rows={3} value={pasted} onChange={(e) => setPasted(e.target.value)} />
          </div>
          <Button
            kind="quiet"
            disabled={!pasted.trim()}
            onClick={async () => {
              if (await act(() => api.pasteQuestions(state.job.id, pasted))) setPasted("");
            }}
          >
            {t("app_paste_add")}
          </Button>
        </div>
      </details>
    </section>
  );
}

function Question({
  question: q,
  disabled,
  unseen,
  save,
}: {
  question: FormQuestion;
  disabled: boolean;
  unseen: boolean;
  save: (values: string[], remember: boolean) => void;
}) {
  const { t } = useI18n();
  const [remember, setRemember] = useState(false);
  const name = useId();
  const answered = q.values.length > 0;
  return (
    <div className="form-question">
      {q.kind !== "multi" && q.options.length > MANY ? (
        <div className="field">
          <label htmlFor={name}>{q.label}</label>
          <select
            id={name}
            value={q.values[0] ?? ""}
            disabled={disabled}
            onChange={(e) => save(e.target.value ? [e.target.value] : [], remember)}
          >
            <option value="">{t("app_choose")}</option>
            {q.options.map((option) => (
              <option key={option}>{option}</option>
            ))}
          </select>
        </div>
      ) : q.options.length > 0 ? (
        <fieldset disabled={disabled}>
          <legend>{q.label}</legend>
          <div className="pills">
            {q.options.map((option) => (
              <label key={option} className="pill">
                <input
                  type={q.kind === "multi" ? "checkbox" : "radio"}
                  name={name}
                  checked={q.values.includes(option)}
                  onChange={(e) =>
                    save(
                      q.kind !== "multi"
                        ? [option]
                        : e.target.checked
                          ? [...q.values, option]
                          : q.values.filter((v) => v !== option),
                      remember,
                    )
                  }
                />
                {option}
              </label>
            ))}
          </div>
        </fieldset>
      ) : (
        <TextBox
          label={q.label}
          rows={(q.values[0] ?? "").length > 80 ? 5 : 2}
          value={q.values[0] ?? ""}
          disabled={disabled}
          save={(value) => save([value], remember)}
        />
      )}
      {!answered && <p className="hint">{t(q.required ? "app_missing" : "app_optional")}</p>}
      {q.status === "check" && (
        <div className="claims" role="alert">
          <p>{t("app_check_answer")}</p>
          <Button kind="quiet" disabled={disabled} onClick={() => save(q.values, remember)}>
            {t("app_claims_yes")}
          </Button>
        </div>
      )}
      {answered && (
        <div className="row">
          {q.options.length === 0 && q.status === "ready" && <Copy text={q.values[0]!} disabled={unseen} />}
          <label className="tick">
            <input
              type="checkbox"
              checked={remember}
              disabled={disabled}
              onChange={(e) => {
                setRemember(e.target.checked);
                if (e.target.checked) save(q.values, true);
              }}
            />
            <span>{t("app_remember")}</span>
          </label>
        </div>
      )}
    </div>
  );
}
