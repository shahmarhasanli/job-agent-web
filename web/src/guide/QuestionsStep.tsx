import { useState, type FormEvent } from "react";
import { api, type AnswerKey } from "../api";
import { useI18n } from "../i18n";
import { Button, Notice, useAction } from "../parts";
import { Field, Title, type StepProps } from "./Guide";

const ALL: AnswerKey[] = ["work_permit", "salary"];

export function QuestionsStep({ state, next }: StepProps) {
  const { t } = useI18n();
  // The first time, only what isn't known. Later, everything can be changed.
  const [asked] = useState(state.step === "questions" ? state.questions : ALL);
  const [answers, setAnswers] = useState(state.answers);
  const { busy, error, run } = useAction();
  return (
    <>
      <Title title="questions_title">{t("questions_text")}</Title>
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          void run(async () => {
            await api.saveAnswers(Object.fromEntries(asked.map((key) => [key, answers[key] ?? ""])));
            await next();
          });
        }}
      >
        {asked.map((key) => (
          <Field key={key} label={t(`question_${key}`)} hint={t(`question_${key}_hint`)}>
            {(ids) => (
              <input
                {...ids}
                value={answers[key] ?? ""}
                maxLength={key === "salary" ? 100 : 300}
                onChange={(e) => setAnswers({ ...answers, [key]: e.target.value })}
              />
            )}
          </Field>
        ))}
        {error && <Notice kind="error">{t(error)}</Notice>}
        <Button type="submit" busy={busy && t("loading")}>
          {t("questions_finish")}
        </Button>
      </form>
    </>
  );
}
