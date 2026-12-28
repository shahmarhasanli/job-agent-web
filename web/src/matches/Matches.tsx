import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { NextAction } from "../applications/Applications";
import { api, errorText, type JobCard, type MatchesState, type Search } from "../api";
import { TEXTS, useI18n, type Text } from "../i18n";
import { Button, Notice, POLL, useAction } from "../parts";
import { Title } from "../guide/Guide";
import { JobLine, ScoredCard } from "./cards";

const WEAK = 50;

export function Matches({ search }: { search: Search }) {
  const { t } = useI18n();
  const navigate = useNavigate();
  const [state, setState] = useState<MatchesState>();
  const [more, setMore] = useState<{ jobs: JobCard[]; total: number }>();
  const [hidden, setHidden] = useState<JobCard[]>([]); // since the page was opened, so it can be undone
  const [broken, setBroken] = useState<Text | null>(null);
  const page = useRef(0);
  const { busy, error, run } = useAction();
  const waiting = !!state && (state.working || state.waiting.length > 0);
  const later = state?.problem === "later";

  const loadMatches = useCallback(async () => {
    const found = await api.matches();
    setState(found);
    setBroken(null);
    return found;
  }, []);
  const loadMore = useCallback(async () => {
    const found = await api.moreJobs(0);
    page.current = 0;
    setMore(found);
    return found;
  }, []);
  const start = useCallback(async () => {
    try {
      const [found, others] = await Promise.all([loadMatches(), loadMore()]);
      const ready = found.first_time && found.has_profile && !found.problem && found.left_today > 0;
      if (ready && !found.working && others.total > 0) {
        await api.findMatches();
        await loadMatches();
      }
    } catch (e) {
      setBroken(errorText(e));
    }
  }, [loadMatches, loadMore]);
  useEffect(() => void start(), [start]);

  useEffect(() => {
    if (!waiting && !later) return;
    const timer = setInterval(() => {
      loadMatches()
        .then((now) => (now.working || now.waiting.length > 0 ? undefined : loadMore()))
        .catch((e) => setBroken(errorText(e)));
    }, waiting ? POLL.soon : POLL.later);
    return () => clearInterval(timer);
  }, [waiting, later, loadMatches, loadMore]);

  if (!state || !more) {
    return broken ? (
      <>
        <Notice kind="error">{t(broken)}</Notice>
        <Button onClick={() => void start()}>{t("error_retry")}</Button>
      </>
    ) : (
      <p role="status">{t("loading")}</p>
    );
  }

  const check = (work: () => Promise<unknown>) =>
    run(async () => {
      await work();
      await loadMatches();
    });
  const prepare = (job: JobCard) =>
    state.has_profile
      ? async () => {
          if (await run(() => api.prepare(job.id))) void navigate(`/applications/${job.id}`);
        }
      : undefined;
  const mark = (job: JobCard, value: JobCard["mark"]) =>
    run(async () => {
      await api.markJob(job.id, value);
      setHidden((list) => [...list.filter((j) => j.id !== job.id), ...(value === "hidden" ? [job] : [])]);
      await Promise.all([loadMatches(), value === "saved" || job.mark === "saved" ? undefined : loadMore()]);
    });
  const judged = new Set(state.jobs.map((j) => j.id));
  const others = more.jobs.filter((j) => !judged.has(j.id)); // the list is only loaded again when all are done
  const strong = state.jobs.filter((j) => j.score >= WEAK);
  const weak = state.jobs.filter((j) => j.score < WEAK);
  const problem = `match_problem_${state.problem}` as Text;
  const nothing = state.jobs.length === 0 && more.total === 0 && !waiting;
  const card = (job: (typeof state.jobs)[number]) => (
    <ScoredCard
      key={job.id}
      job={job}
      busy={busy}
      prepare={job.closed ? undefined : prepare(job)}
      mark={(value) => void mark(job, value)}
    />
  );

  return (
    <div className="matches">
      <NextAction />
      <Title title="match_title">
        {search.titles.length > 0 && <>{t("match_for", { titles: search.titles.join(", ") })} </>}
        <Link to="/profile">{t("match_change")}</Link>
      </Title>

      {state.working && (
        <div className="working" role="status">
          <span className="spinner" aria-hidden="true" />
          {t(state.jobs.length > 0 ? "match_working_more" : "match_working")}
        </div>
      )}
      {!waiting && problem in TEXTS.en && <Notice kind={later ? "good" : "error"}>{t(problem)}</Notice>}
      {error && <Notice kind="error">{t(error)}</Notice>}
      {broken && <Notice kind="error">{t(broken)}</Notice>}
      {!state.has_profile && (
        <Notice kind="good">
          {t("match_no_profile")} <Link to="/profile">{t("match_add_cv")}</Link>
        </Notice>
      )}
      {nothing && <p>{t(search.titles.length > 0 ? "match_none" : "match_no_titles")}</p>}
      {hidden.map((job) => (
        <Notice key={job.id} kind="good">
          {t("match_hidden", { title: job.title })}{" "}
          <Button kind="link" disabled={busy} onClick={() => void mark(job, "")}>
            {t("match_undo")}
          </Button>
        </Notice>
      ))}

      {strong.map(card)}
      {weak.length > 0 && (
        <details>
          <summary>{t("match_weak", { count: String(weak.length) })}</summary>
          <div className="matches">{weak.map(card)}</div>
        </details>
      )}

      {others.length > 0 && (
        <section className="more">
          <h2>{t("match_more")}</h2>
          <p>
            {t(state.first_time ? "match_more_first" : "match_more_text")}{" "}
            {state.has_profile &&
              (state.left_today > 0 ? t("match_left", { count: String(state.left_today) }) : t("match_left_none"))}
          </p>
          {state.has_profile && state.left_today > 0 && (
            <Button busy={waiting && t("match_checking")} disabled={busy} onClick={() => check(api.findMatches)}>
              {t("match_find")}
            </Button>
          )}
          {others.map((job) => (
            <JobLine
              key={job.id}
              job={job}
              checking={state.waiting.includes(job.id)}
              check={
                state.has_profile && state.left_today > 0 && !state.working
                  ? () => void check(() => api.scoreJob(job.id))
                  : undefined
              }
              busy={busy}
              prepare={prepare(job)}
              hide={() => void mark(job, "hidden")}
            />
          ))}
          {more.jobs.length < more.total && (
            <Button
              kind="quiet"
              busy={busy && t("loading")}
              onClick={() =>
                run(async () => {
                  const found = await api.moreJobs(page.current + 1);
                  page.current += 1;
                  setMore((now) => {
                    const known = new Set(now?.jobs.map((j) => j.id));
                    return { jobs: [...(now?.jobs ?? []), ...found.jobs.filter((j) => !known.has(j.id))], total: found.total };
                  });
                })
              }
            >
              {t("match_show_more")}
            </Button>
          )}
        </section>
      )}
    </div>
  );
}
