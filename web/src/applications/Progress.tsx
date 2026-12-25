import { api, type Stage } from "../api";
import { useI18n, type Text } from "../i18n";
import { Button, Copy } from "../parts";
import type { PartProps } from "./Application";

export const STAGES: Exclude<Stage, "">[] = ["applied", "replied", "interview", "offer", "rejected"];

/** Sending it on the employer's page, and what happened then. */
export function Progress({ state, act }: PartProps) {
  const { t, language } = useI18n();
  const { job, stage } = state;
  const set = (value: Stage) => () => act(() => api.setStage(job.id, value));
  const due = !!state.remind_at && new Date(state.remind_at) <= new Date();
  const date = (at: string) => new Date(at).toLocaleDateString(language);

  if (!stage) {
    return (
      <section className="ask">
        <h2>{t(state.opened_at ? "app_did_you" : "app_apply")}</h2>
        {!state.opened_at && <p>{t("app_apply_text")}</p>}
        <div className="row">
          {state.opened_at && (
            <>
              <Button onClick={set("applied")}>
                {t("app_yes_applied")}
              </Button>
              <Button kind="quiet" onClick={() => act(() => api.remind(job.id, "not_yet"))}>
                {t("app_not_yet")}
              </Button>
            </>
          )}
          {!state.closed && (
            <a
              className={`button ${state.opened_at ? "link" : "main"}`}
              href={job.url}
              target="_blank"
              rel="noopener noreferrer"
              onClick={() => void act(() => api.remind(job.id, "opened"))}
            >
              {t("app_open")}
            </a>
          )}
          {!state.opened_at && (
            <Button kind="link" onClick={set("applied")}>
              {t("app_already")}
            </Button>
          )}
        </div>
      </section>
    );
  }
  return (
    <section className="ask">
      <h2>{t("app_progress")}</h2>
      <p>{t("app_applied_on", { date: date(state.applied_at!) })}</p>
      <fieldset>
        <legend>{t("app_stage")}</legend>
        <div className="pills">
          {STAGES.map((value) => (
            <label key={value} className="pill">
              <input type="radio" name="stage" checked={stage === value} onChange={set(value)} />
              {t(`stage_${value}` as Text)}
            </label>
          ))}
        </div>
      </fieldset>
      {stage === "offer" && <p>{t("app_offer")}</p>}
      {due && (
        <>
          <p>{t("app_follow_up")}</p>
          <blockquote className="lines">{state.follow_up}</blockquote>
          <div className="row">
            <Copy text={state.follow_up} />
            <Button kind="quiet" onClick={() => act(() => api.remind(job.id, "followed_up"))}>
              {t("app_followed_up")}
            </Button>
            <Button kind="link" onClick={() => act(() => api.remind(job.id, "stop"))}>
              {t("app_stop")}
            </Button>
          </div>
        </>
      )}
      {state.remind_at && !due && <p className="hint">{t("app_reminder", { date: date(state.remind_at) })}</p>}
      <Button kind="link" onClick={set("")}>
        {t("app_not_applied")}
      </Button>
    </section>
  );
}
