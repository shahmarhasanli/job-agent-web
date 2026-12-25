import { useCallback, useEffect, useState } from "react";
import { api, errorText, type AdminOverview } from "../api";
import { TEXTS, useI18n, type Text } from "../i18n";
import { Button, Notice } from "../parts";

const STEPS = ["cv", "search", "matches", "application", "applied"] as const;

/** For the site's owner: counts and cost, never anything about one person. */
export function AdminPage() {
  const { t, language } = useI18n();
  const [found, setFound] = useState<AdminOverview>();
  const [error, setError] = useState<Text | null>(null);
  const load = useCallback(() => {
    setError(null);
    api.admin().then(setFound, (e) => setError(errorText(e)));
  }, []);
  useEffect(load, [load]);

  const count = (n: number) => n.toLocaleString(language);
  const usd = (n: number) => `$${n.toFixed(2)}`;
  if (!found) {
    return error ? (
      <>
        <Notice kind="error">{t(error)}</Notice>
        <Button onClick={load}>{t("error_retry")}</Button>
      </>
    ) : (
      <p role="status">{t("loading")}</p>
    );
  }
  const used = found.limit_usd > 0 ? found.spent_usd / found.limit_usd : 1;
  return (
    <div className="admin">
      <h1>{t("admin_title")}</h1>
      {!found.worker_ok && <Notice kind="error">{t("admin_worker")}</Notice>}
      <section>
        <h2>{t("admin_people")}</h2>
        <dl>
          <Fact name={t("admin_all")} value={count(found.people)} />
          <Fact name={t("admin_new")} value={count(found.new_this_week)} />
          <Fact name={t("admin_active")} value={count(found.active_this_week)} />
        </dl>
        <h3>{t("admin_steps")}</h3>
        <dl>
          {STEPS.map((step) => (
            <Fact
              key={step}
              name={t(`admin_step_${step}`)}
              value={count(found.steps[step])}
              share={found.people ? found.steps[step] / found.people : 0}
            />
          ))}
        </dl>
      </section>
      <section>
        <h2>{t("admin_cost")}</h2>
        <p>{t("admin_spent", { spent: usd(found.spent_usd), limit: usd(found.limit_usd) })}</p>
        <progress max={1} value={Math.min(1, used)} aria-label={t("admin_cost")} />
        {found.people_with_ai > 0 && (
          <p>{t("admin_average", { usd: usd(found.spent_usd / found.people_with_ai) })}</p>
        )}
        <dl>
          {found.purposes.map(({ purpose, calls, usd: cost }) => {
            const key = `admin_purpose_${purpose}` as Text;
            const name = key in TEXTS.en ? t(key) : purpose;
            return <Fact key={purpose} name={`${name} (${count(calls)})`} value={usd(cost)} />;
          })}
        </dl>
      </section>
      <section>
        <h2>{t("admin_jobs")}</h2>
        <dl>
          <Fact name={t("admin_open_jobs")} value={count(found.open_jobs)} />
          <Fact name={t("admin_boards")} value={count(found.boards)} />
          <Fact name={t("admin_waiting")} value={count(found.waiting_tasks)} />
        </dl>
        {found.broken_boards.length > 0 && (
          <details>
            <summary>{t("admin_broken", { count: count(found.broken_boards.length) })}</summary>
            <ul>
              {found.broken_boards.map((b) => (
                <li key={`${b.source}/${b.name}`}>
                  {b.name} ({b.source}): {b.problem}
                </li>
              ))}
            </ul>
          </details>
        )}
      </section>
    </div>
  );
}

function Fact({ name, value, share }: { name: string; value: string; share?: number }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>
        {value}
        {share !== undefined && <span className="share"> {Math.round(share * 100)}%</span>}
      </dd>
    </div>
  );
}
