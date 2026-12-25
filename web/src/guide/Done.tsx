import type { ReactNode } from "react";
import { Link } from "react-router";
import type { Step } from "../api";
import { useI18n, type Text } from "../i18n";
import { Button } from "../parts";
import { Title, type StepProps } from "./Guide";
import { StoredCv } from "./StoredCv";

export function Done(props: StepProps) {
  const { state, go } = props;
  const { t } = useI18n();
  const { facts, search, answers } = state;
  const name = facts.find((f) => f.label === "name")?.text;
  const job = facts.find((f) => f.kind === "role");
  const where = [
    ...search.regions.map((r) => t(`region_${r}` as Text)),
    ...search.workplaces.map((w) => t(`workplace_${w}` as Text)),
    search.salary,
  ].filter(Boolean);
  const answered = Object.values(answers).filter(Boolean);

  const card = (title: Text, step: Step, body: ReactNode) => (
    <section>
      <div>
        <h2>{t(title)}</h2>
        {body}
      </div>
      <Button kind="quiet" aria-label={`${t("guide_edit")}: ${t(title)}`} onClick={() => go(step)}>
        {t("guide_edit")}
      </Button>
    </section>
  );
  return (
    <>
      <Title title="done_title">{t("done_text")}</Title>
      {card(
        "done_profile",
        facts.length > 0 ? "check" : "cv",
        facts.length > 0 ? (
          <p>{[name, job && [job.text, job.organization].filter(Boolean).join(", ")].filter(Boolean).join(" · ")}</p>
        ) : (
          <p>{t("done_profile_none")}</p>
        ),
      )}
      <StoredCv {...props} />
      {card(
        "done_search",
        "search",
        <>
          <p>{search.titles.join(", ") || t("done_search_any")}</p>
          {where.length > 0 && <p>{where.join(" · ")}</p>}
        </>,
      )}
      {card("done_answers", "questions", <p>{answered.join(" · ") || t("done_answers_none")}</p>)}
      <Link className="button main" to="/">
        {t("done_matches")}
      </Link>
    </>
  );
}
