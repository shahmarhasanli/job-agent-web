import { useState, type DragEvent, type FormEvent } from "react";
import { api, type ShortProfile } from "../api";
import { TEXTS, useI18n, type Text } from "../i18n";
import { Button, Notice, useAction } from "../parts";
import { Field, Title, type StepProps } from "./Guide";
import { StoredCv } from "./StoredCv";

type Way = "file" | "text" | "talk" | "short";
const WAYS: Way[] = ["file", "text", "talk", "short"];
const EMPTY: ShortProfile = { name: "", title: "", organization: "", start: "", end: "", location: "", skills: "" };
const SHORT: [keyof ShortProfile, Text, Text?][] = [
  ["title", "short_job"],
  ["organization", "short_company"],
  ["start", "short_start"],
  ["end", "short_end", "short_end_hint"],
  ["skills", "short_skills", "short_skills_hint"],
  ["location", "short_location"],
  ["name", "short_name"],
];

export function CvStep(props: StepProps) {
  const { state, next, go, setKept } = props;
  const { t } = useI18n();
  const blocked = ["person_limit", "site_limit", "unavailable", "later"].includes(state.problem);
  const [way, setWay] = useState<Way>(blocked ? "short" : "file");
  const [over, setOver] = useState(false);
  const [text, setText] = useState("");
  const [short, setShort] = useState(EMPTY);
  const { busy, error, setError, run } = useAction();
  const problem = `problem_${state.problem}` as Text;
  const send = (work: () => Promise<unknown>) =>
    run(async () => {
      await work();
      await next();
    });
  const upload = (file: File) => send(async () => setKept((await api.sendCv(file)).kept));

  function drop(event: DragEvent) {
    event.preventDefault();
    setOver(false);
    const file = event.dataTransfer.files[0];
    if (file && !busy) void upload(file);
  }

  return (
    <>
      <Title title="cv_title">{t("cv_text")}</Title>
      {problem in TEXTS.en && !error && !busy && <Notice kind={state.problem === "later" ? "good" : "error"}>{t(problem)}</Notice>}
      {state.facts.length > 0 && <Notice kind="good">{t("cv_replace")}</Notice>}

      {way === "file" && (
        <div
          className={`drop ${over ? "over" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={drop}
        >
          {busy ? (
            <p role="status">{t("cv_sending")}</p>
          ) : (
            <>
              <p className="drop-title">{t("cv_drop")}</p>
              <label className="button main">
                {t("cv_choose")}
                <input
                  type="file"
                  accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = ""; // so the same file can be chosen again
                    if (file) void upload(file);
                  }}
                />
              </label>
              <p className="hint">{t("cv_types")}</p>
            </>
          )}
        </div>
      )}

      {(way === "text" || way === "talk") && (
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void send(() => api.sendText(text));
          }}
        >
          <Field
            label={t(way === "text" ? "cv_paste_label" : "cv_talk_label")}
            hint={way === "talk" ? t("cv_talk_hint") : undefined}
          >
            {(ids) => <textarea {...ids} rows={10} value={text} onChange={(e) => setText(e.target.value)} />}
          </Field>
          <Button type="submit" disabled={!text.trim()} busy={busy && t("cv_sending")}>
            {t("cv_send_text")}
          </Button>
        </form>
      )}

      {way === "short" && (
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void send(() => api.sendShort(short));
          }}
        >
          {SHORT.map(([key, label, hint]) => (
            <Field key={key} label={t(label)} hint={hint && t(hint)}>
              {(ids) => (
                <input
                  {...ids}
                  value={short[key]}
                  maxLength={key === "skills" ? 1000 : key === "start" || key === "end" ? 40 : 200}
                  onChange={(e) => setShort({ ...short, [key]: e.target.value })}
                />
              )}
            </Field>
          ))}
          <Button type="submit" disabled={!short.title.trim()} busy={busy && t("loading")}>
            {t("guide_continue")}
          </Button>
        </form>
      )}

      {error && <Notice kind="error">{t(error)}</Notice>}
      {way !== "short" && <p className="hint">{t("cv_privacy")}</p>}

      {state.cv_file && <StoredCv {...props} />}
      <section className="ways" aria-label={t("cv_other")}>
        <h2>{t("cv_other")}</h2>
        <div className="row">
          {WAYS.filter((w) => w !== way).map((w) => (
            <Button
              key={w}
              kind="quiet"
              disabled={busy}
              onClick={() => {
                setWay(w);
                setError(null);
              }}
            >
              {t(`cv_way_${w}`)}
            </Button>
          ))}
          <Button
            kind="link"
            disabled={busy}
            onClick={() => (state.facts.length > 0 ? go(null) : send(() => api.skip("cv")))}
          >
            {t(state.facts.length > 0 ? "cancel" : "guide_skip")}
          </Button>
        </div>
      </section>
    </>
  );
}
