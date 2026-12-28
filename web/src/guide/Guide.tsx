import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { api, errorText, type GuideState, type Step } from "../api";
import { useI18n, type Text } from "../i18n";
import { Matches } from "../matches/Matches";
import { Button, Notice, POLL } from "../parts";
import { CheckStep } from "./CheckStep";
import { CvStep } from "./CvStep";
import { Done } from "./Done";
import { QuestionsStep } from "./QuestionsStep";
import { Reading } from "./Reading";
import { SearchStep } from "./SearchStep";

const NUMBER: Partial<Record<Step, number>> = { cv: 1, reading: 1, check: 2, search: 3, questions: 4 };

export type StepProps = {
  state: GuideState;
  /** Loads the new state and goes to whatever comes next. */
  next: () => Promise<void>;
  /** Loads the new state and stays on this step. */
  refresh: () => Promise<void>;
  go: (step: Step | null) => void;
  /** Says on the next steps whether the uploaded file was kept. */
  setKept: (kept: boolean) => void;
};

/** The steps that are left. Then `done` says what to show. */
export function Guide({ done }: { done: "matches" | "profile" }) {
  const { t } = useI18n();
  const [state, setState] = useState<GuideState>();
  const [chosen, setChosen] = useState<Step | null>(null); // a step someone went back to
  const [kept, setKept] = useState(true);
  const [error, setError] = useState<Text | null>(null);

  const refresh = useCallback(async () => {
    setState(await api.guide());
    setError(null);
  }, []);
  const next = useCallback(async () => {
    await refresh();
    setChosen(null);
  }, [refresh]);
  const load = useCallback(() => void refresh().catch((e) => setError(errorText(e))), [refresh]);
  useEffect(load, [load]);

  const step = state?.step === "reading" ? "reading" : (chosen ?? state?.step);
  const english = state?.english;
  const later = state?.problem === "later" || (step === "check" && english === "later");
  useEffect(() => {
    const soon = step === "reading" || (step === "check" && english === "working");
    if (!soon && !later) return;
    const timer = setInterval(load, soon ? POLL.soon : POLL.later);
    return () => clearInterval(timer);
  }, [step, english, later, load]);

  if (!state || !step) {
    return error ? (
      <>
        <Notice kind="error">{t(error)}</Notice>
        <Button onClick={load}>{t("error_retry")}</Button>
      </>
    ) : (
      <p role="status">{t("loading")}</p>
    );
  }
  const props: StepProps = { state, next, refresh, go: setChosen, setKept };
  const number = NUMBER[step];
  return (
    <div className="guide" key={step}>
      {number && (
        <div className="progress">
          <span>{t("guide_step", { step: String(number) })}</span>
          <progress max={4} value={number} aria-hidden="true" />
        </div>
      )}
      {!kept && (step === "reading" || step === "check") && <Notice kind="error">{t("file_not_kept")}</Notice>}
      {state.problem === "later" && step !== "cv" && <Notice kind="good">{t("new_cv_later")}</Notice>}
      {step === "cv" && <CvStep {...props} />}
      {step === "reading" && <Reading />}
      {step === "check" && <CheckStep {...props} />}
      {step === "search" && <SearchStep {...props} />}
      {step === "questions" && <QuestionsStep {...props} />}
      {step === "done" && (done === "matches" ? <Matches search={state.search} /> : <Done {...props} />)}
      {error && <Notice kind="error">{t(error)}</Notice>}
    </div>
  );
}

/** A step's heading. It takes the focus, so a screen reader and the page both start at the top. */
export function Title({ title, children }: { title: Text; children?: ReactNode }) {
  const { t } = useI18n();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }, []);
  return (
    <div className="title">
      <h1 ref={heading} tabIndex={-1}>
        {t(title)}
      </h1>
      {children && <p className="lead">{children}</p>}
    </div>
  );
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: (ids: { id: string; "aria-describedby"?: string }) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint && (
        <p className="hint" id={`${id}-hint`}>
          {hint}
        </p>
      )}
      {children({ id, "aria-describedby": hint ? `${id}-hint` : undefined })}
    </div>
  );
}
