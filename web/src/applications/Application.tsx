import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api, errorText, type ApplicationState, type Draft } from "../api";
import { TEXTS, useI18n, type Text } from "../i18n";
import { Title } from "../guide/Guide";
import { Facts } from "../matches/cards";
import { Button, Notice, POLL, useAction } from "../parts";
import { CvEditor } from "./CvEditor";
import { EnglishLines } from "./EnglishLines";
import { LetterEditor } from "./LetterEditor";
import { Progress } from "./Progress";
import { Questions } from "./Questions";
import { Visa } from "./Visa";


/** Everything for one job, from top to bottom in the order a person needs it. */
export function Application() {
  const { t } = useI18n();
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const [state, setState] = useState<ApplicationState>();
  const [broken, setBroken] = useState<Text | null>(null);
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Text | null>(null);
  const deleting = useAction();
  // Changes are sent one after another, so quick edits in two fields can't undo each other.
  const queue = useRef(Promise.resolve());
  const changes = useRef(0);
  const waiting = useRef(0);

  const load = useCallback(async () => {
    const before = changes.current;
    const found = await api.application(id);
    if (waiting.current > 0 || changes.current !== before) return; // older than what the page shows
    setState(found);
    setBroken(null);
  }, [id]);
  const start = useCallback(() => void load().catch((e) => setBroken(errorText(e))), [load]);
  useEffect(start, [start]);
  const working = !!state?.working || state?.english === "working";
  const waits = !!state && ["later", "rest_later"].includes(state.problem);
  const later = waits || state?.english === "later";
  useEffect(() => {
    if (!working && !later) return;
    const timer = setInterval(start, working ? POLL.soon : POLL.later);
    return () => clearInterval(timer);
  }, [working, later, start]);

  if (!state) {
    return broken ? (
      <>
        <Notice kind="error">{t(broken)}</Notice>
        <Button onClick={start}>{t("error_retry")}</Button>
        <Link to="/applications">{t("app_all")}</Link>
      </>
    ) : (
      <p role="status">{t("loading")}</p>
    );
  }
  const { job, draft } = state;
  async function act(work: () => Promise<unknown>): Promise<boolean> {
    changes.current += 1;
    waiting.current += 1;
    setBusy(true);
    setError(null);
    const mine = queue.current.then(work);
    queue.current = mine.then(
      () => undefined,
      () => undefined,
    );
    let worked = true;
    try {
      await mine;
    } catch (e) {
      worked = false;
      setError(errorText(e));
    }
    waiting.current -= 1;
    if (waiting.current === 0) {
      // After trouble the page keeps what the person typed.
      if (worked) await load().catch((e) => setBroken(errorText(e)));
      if (waiting.current === 0) setBusy(false);
    }
    return worked;
  }
  const save = (change: Partial<Draft>) => {
    const changed = { ...draft!, ...change };
    setState({ ...state, draft: changed });
    return act(() => api.saveDraft(id, changed));
  };
  const approve = (words: string[]) => void act(() => api.approve(id, words));
  const problem = `app_problem_${state.problem}` as Text;
  const settled = () => queue.current;
  // Nothing leaves the site before the person has seen its English version.
  const unseen = state.english === "working" || state.english_lines.some((f) => f.english);
  const parts = { state, busy, unseen, act, save, settled, approve };

  return (
    <div className="guide application">
      <Title title="app_title">
        <strong>{job.title}</strong>
      </Title>
      <Facts job={job} />
      {state.closed && <Notice kind="error">{t("job_closed")}</Notice>}
      {error && <Notice kind="error">{t(error)}</Notice>}
      {broken && <Notice kind="error">{t(broken)}</Notice>}

      {state.working === "prepare" && (
        <div className="working" role="status">
          <span className="spinner" aria-hidden="true" />
          {t("app_working")}
        </div>
      )}
      {state.working !== "prepare" && (
        <>
          {problem in TEXTS.en && (
            <Notice kind={waits ? "good" : "error"}>{t(state.by_ai && !waits ? "app_problem_answers" : problem)}</Notice>
          )}
          {(!draft || state.outdated) && (
            <section className="ask">
              <p>{t(draft ? "app_outdated" : "app_not_written")}</p>
              {!state.closed && (
                <Button busy={busy && t("loading")} onClick={() => act(() => api.prepare(id))}>
                  {t("app_write")}
                </Button>
              )}
            </section>
          )}
          {draft && !state.outdated && (
            <>
              {(state.stage || state.opened_at) && <Progress {...parts} />}
              <EnglishLines {...parts} />
              <CvEditor {...parts} />
              <LetterEditor {...parts} />
              <Questions {...parts} />
              <Visa {...parts} />
              {!state.stage && !state.opened_at && <Progress {...parts} />}
              {!state.closed && state.left_this_month > 0 && (
                <details>
                  <summary>{t("app_again")}</summary>
                  <div className="stack">
                    <p>{t("app_again_text", { count: String(state.left_this_month) })}</p>
                    <Button kind="quiet" onClick={() => act(() => api.prepare(id))}>
                      {t("app_again_yes")}
                    </Button>
                  </div>
                </details>
              )}
            </>
          )}
        </>
      )}

      {sure ? (
        <section className="ask">
          <p>{t("app_delete_ask")}</p>
          {deleting.error && <Notice kind="error">{t(deleting.error)}</Notice>}
          <div className="row">
            <Button
              kind="danger"
              busy={deleting.busy && t("loading")}
              onClick={async () => {
                if (await deleting.run(() => api.deleteApplication(id)))
                  void navigate("/applications", { replace: true });
              }}
            >
              {t("app_delete_yes")}
            </Button>
            <Button kind="quiet" onClick={() => setSure(false)}>
              {t("app_delete_no")}
            </Button>
          </div>
        </section>
      ) : (
        <Button kind="link" onClick={() => setSure(true)}>
          {t("app_delete")}
        </Button>
      )}
    </div>
  );
}

export type PartProps = {
  state: ApplicationState;
  busy: boolean;
  /** English lines are still being made or wait for a look: no downloads and no copying. */
  unseen: boolean;
  /** Does something and loads the page's state again. */
  act: (work: () => Promise<unknown>) => Promise<boolean>;
  save: (change: Partial<Draft>) => Promise<boolean>;
  /** Waits until everything typed so far is saved. */
  settled: () => Promise<void>;
  approve: (words: string[]) => void;
};

/** Words that the profile doesn't show. Nobody can download them before saying they're true. */
export function Claims({ words, approve }: { words?: string[]; approve: (w: string[]) => void }) {
  const { t } = useI18n();
  if (!words) return null;
  return (
    <div className="claims" role="alert">
      <p>{t("app_claims", { words: words.join(", ") })}</p>
      <Button kind="quiet" onClick={() => approve(words)}>
        {t("app_claims_yes")}
      </Button>
    </div>
  );
}

export function Downloads({
  id,
  document,
  blocked,
  settled,
}: {
  id: number;
  document: "cv" | "letter";
  blocked: boolean;
  settled: () => Promise<void>;
}) {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  async function download(form: "pdf" | "docx") {
    await settled();
    const { name, blob } = await api.file(id, document, form);
    const url = URL.createObjectURL(blob);
    Object.assign(window.document.createElement("a"), { href: url, download: name }).click();
    URL.revokeObjectURL(url);
  }
  return (
    <>
      <div className="row">
        <Button disabled={blocked} busy={busy && t("app_making")} onClick={() => run(() => download("pdf"))}>
          {t(document === "cv" ? "app_cv_pdf" : "app_letter_pdf")}
        </Button>
        <Button kind="quiet" disabled={blocked || busy} onClick={() => run(() => download("docx"))}>
          {t("app_word")}
        </Button>
      </div>
      {error && <Notice kind="error">{t(error)}</Notice>}
    </>
  );
}
