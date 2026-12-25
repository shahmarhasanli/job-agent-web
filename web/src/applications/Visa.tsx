import { api } from "../api";
import { useI18n } from "../i18n";
import { Button, Copy } from "../parts";
import type { PartProps } from "./Application";

/** Only for jobs whose advert doesn't promise help: a question to send before applying. */
export function Visa({ state, unseen, act }: PartProps) {
  const { t, language } = useI18n();
  const { visa, job } = state;
  if ((job.relocation === "help" && !visa.asked_at) || state.stage) return null;
  const say = (action: "asked" | "help" | "none" | "forget") => () => act(() => api.visa(job.id, action));
  const date = visa.asked_at && new Date(visa.asked_at).toLocaleDateString(language);
  return (
    <details open={(!!visa.asked_at && !visa.answer) || undefined}>
      <summary>{t("app_visa")}</summary>
      <div className="stack">
        {!visa.asked_at && (
          <>
            <p>{t(job.relocation === "none" ? "app_visa_none" : "app_visa_text")}</p>
            <blockquote>{visa.message}</blockquote>
            <div className="row">
              <Copy text={visa.message} disabled={unseen} />
              <Button kind="quiet" onClick={say("asked")}>
                {t("app_visa_sent")}
              </Button>
            </div>
          </>
        )}
        {visa.asked_at && !visa.answer && (
          <>
            <p>{t("app_visa_waiting", { date: date! })}</p>
            <div className="row">
              <Button kind="quiet" onClick={say("help")}>
                {t("app_visa_yes")}
              </Button>
              <Button kind="quiet" onClick={say("none")}>
                {t("app_visa_no")}
              </Button>
              <Button kind="quiet" onClick={say("asked")}>
                {t("app_visa_again")}
              </Button>
              <Button kind="link" onClick={say("forget")}>
                {t("app_visa_forget")}
              </Button>
            </div>
          </>
        )}
        {visa.answer && (
          <>
            <p>{t(visa.answer === "help" ? "app_visa_helps" : "app_visa_helps_not")}</p>
            <Button kind="link" onClick={say("forget")}>
              {t("app_visa_forget")}
            </Button>
          </>
        )}
      </div>
    </details>
  );
}
