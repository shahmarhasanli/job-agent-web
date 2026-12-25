import { Link } from "react-router";
import type { JobCard, ScoredJob } from "../api";
import { TEXTS, useI18n, type Text } from "../i18n";
import { Button } from "../parts";

const LEVELS: [number, Text][] = [
  [85, "level_great"],
  [70, "level_good"],
  [50, "level_partial"],
  [0, "level_weak"],
];

export function Facts({ job }: { job: JobCard }) {
  const { t } = useI18n();
  const extra = job.locations.length - 2;
  const workplace = `workplace_${job.workplace}`;
  const parts = [
    job.locations.slice(0, 2).join("; ") + (extra > 0 ? ` ${t("job_places", { count: String(extra) })}` : ""),
    workplace in TEXTS.en ? t(workplace as Text) : "",
    job.salary,
  ];
  return (
    <>
      <p className="company">{job.company}</p>
      <p>{parts.filter(Boolean).join(" · ")}</p>
      {job.relocation !== "unstated" && (
        <p className="visa">{t(job.relocation === "help" ? "visa_help" : "visa_none")}</p>
      )}
    </>
  );
}

function Advert({ job, kind }: { job: JobCard; kind: "main" | "quiet" | "link" }) {
  const { t } = useI18n();
  return (
    <a
      className={`button ${kind}`}
      href={job.url}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`${t("job_open")}: ${job.title}, ${job.company}`}
    >
      {t("job_open")}
    </a>
  );
}

function Prepare(props: { job: JobCard; busy: boolean; prepare?: () => void; kind: "main" | "link" }) {
  const { job, busy, prepare, kind } = props;
  const { t } = useI18n();
  if (job.application) {
    return (
      <Link className={`button ${kind}`} to={`/applications/${job.id}`}>
        {t("job_application")}
      </Link>
    );
  }
  return (
    prepare && (
      <Button kind={kind} disabled={busy} onClick={prepare}>
        {t("job_prepare")}
      </Button>
    )
  );
}

export function ScoredCard({
  job,
  busy,
  prepare,
  mark,
}: {
  job: ScoredJob;
  busy: boolean;
  prepare?: () => void;
  mark: (value: JobCard["mark"]) => void;
}) {
  const { t } = useI18n();
  const level = LEVELS.find(([from]) => job.score >= from)![1];
  const list = (title: Text, items: string[]) =>
    items.length > 0 && (
      <div>
        <h3>{t(title)}</h3>
        <ul>
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </div>
    );
  return (
    <article className="job">
      <div className="job-top">
        <div>
          <h2>{job.title}</h2>
          <Facts job={job} />
        </div>
        <p className={`score ${level}`}>
          <strong>{job.score}</strong>
          <span>{t(level)}</span>
        </p>
      </div>
      <p>{job.summary}</p>
      {job.can_apply === "no" && <p className="visa">{t("job_cannot_apply")}</p>}
      {job.closed && <p className="visa">{t("job_closed")}</p>}
      {job.outdated && <p className="hint">{t("job_outdated")}</p>}
      <details>
        <summary>{t("job_why")}</summary>
        <div className="why">
          {list("job_strengths", job.strengths)}
          {list("job_gaps", job.gaps)}
          {list("job_concerns", job.concerns)}
          {job.relocation_quote && (
            <div>
              <h3>{t("job_quote")}</h3>
              <blockquote>{job.relocation_quote}</blockquote>
            </div>
          )}
        </div>
      </details>
      <div className="row">
        <Prepare job={job} busy={busy} prepare={prepare} kind="main" />
        {!job.closed && <Advert job={job} kind={prepare || job.application ? "quiet" : "main"} />}
        <Button
          kind="quiet"
          disabled={busy}
          aria-pressed={job.mark === "saved"}
          onClick={() => mark(job.mark === "saved" ? "" : "saved")}
        >
          {t(job.mark === "saved" ? "job_saved" : "job_save")}
        </Button>
        <Button kind="link" disabled={busy} onClick={() => mark("hidden")}>
          {t("job_hide")}
        </Button>
      </div>
    </article>
  );
}

export function JobLine({
  job,
  checking,
  busy,
  check,
  prepare,
  hide,
}: {
  job: JobCard;
  checking: boolean;
  busy: boolean;
  check?: () => void;
  prepare?: () => void;
  hide: () => void;
}) {
  const { t } = useI18n();
  return (
    <article className="job-line">
      <div>
        <h3>{job.title}</h3>
        <Facts job={job} />
      </div>
      <div className="row">
        {(check || checking) && (
          <Button kind="quiet" disabled={busy} busy={checking && t("match_checking")} onClick={check}>
            {t("job_check")}
          </Button>
        )}
        <Prepare job={job} busy={busy} prepare={prepare} kind="link" />
        <Advert job={job} kind="link" />
        <Button kind="link" disabled={busy} onClick={hide}>
          {t("job_hide")}
        </Button>
      </div>
    </article>
  );
}
