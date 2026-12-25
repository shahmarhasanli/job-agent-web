import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { api, errorText, type Item, type Overview } from "../api";
import { useI18n, type Text } from "../i18n";
import { Title } from "../guide/Guide";
import { Button, Notice } from "../parts";

const POLL = 3000;

/** What one application needs now. */
export function useNeed() {
  const { t } = useI18n();
  return (item: Item): string => {
    if (item.remind) return t(`need_${item.remind}` as Text, { company: item.job.company });
    if (item.working) return t("need_working");
    if (item.stage) return t(`stage_${item.stage}` as Text);
    if (item.closed) return t("job_closed");
    return t(item.ready ? "need_ready" : "app_not_written");
  };
}

export function Applications() {
  const { t } = useI18n();
  const need = useNeed();
  const [found, setFound] = useState<Overview>();
  const [error, setError] = useState<Text | null>(null);
  const load = useCallback(() => {
    api
      .applications()
      .then((all) => {
        setFound(all);
        setError(null);
      })
      .catch((e) => setError(errorText(e)));
  }, []);
  useEffect(load, [load]);
  const working = found?.items.some((i) => i.working);
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(load, POLL);
    return () => clearInterval(timer);
  }, [working, load]);

  return (
    <div className="matches">
      <Title title="apps_title">{found && found.items.length > 0 && t("apps_text")}</Title>
      {error && (
        <>
          <Notice kind="error">{t(error)}</Notice>
          <Button onClick={load}>{t("error_retry")}</Button>
        </>
      )}
      {!found && !error && <p role="status">{t("loading")}</p>}
      {found?.items.length === 0 && (
        <>
          <p>{t("apps_none")}</p>
          <Link className="button main" to="/">
            {t("done_matches")}
          </Link>
        </>
      )}
      <ul className="apps">
        {found?.items.map((item) => (
          <li key={item.job.id}>
            <Link className={item.remind ? "app due" : "app"} to={`/applications/${item.job.id}`}>
              <strong>{item.job.title}</strong>
              <span>{item.job.company}</span>
              <span className="need">{need(item)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The one next thing to do, on the first page. Nothing when there is none. */
export function NextAction() {
  const { t } = useI18n();
  const need = useNeed();
  const [found, setFound] = useState<Overview>();
  useEffect(() => {
    // The page is useful without it, so trouble here stays quiet.
    api.applications().then(setFound, () => undefined);
  }, []);
  const first = found?.items.find((i) => i.remind);
  if (!found || (!first && found.ready === 0)) return null;
  const ready = found.items.filter((i) => i.ready && !i.stage && !i.closed);
  const target = first ?? (ready.length === 1 ? ready[0] : null);
  return (
    <section className="next" aria-label={t("next_title")}>
      <p>
        {first
          ? need(first)
          : target
            ? t("next_ready_one", { company: target.job.company })
            : t("next_ready", { count: String(found.ready) })}
      </p>
      <Link className="button main" to={target ? `/applications/${target.job.id}` : "/applications"}>
        {t("next_go")}
      </Link>
    </section>
  );
}
