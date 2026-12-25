import { useI18n } from "../i18n";
import { Claims, Downloads, type PartProps } from "./Application";
import { TextBox } from "./TextBox";

export function CvEditor({ state, unseen, save, settled, approve }: PartProps) {
  const { t } = useI18n();
  const draft = state.draft!;
  const shown = new Map(draft.bullets.map((b) => [b.fact_id, b.text]));
  const claimed = Object.keys(state.unsupported).some((place) => place !== "letter");

  const setLine = (id: string, text: string) =>
    save({
      bullets: shown.has(id)
        ? draft.bullets.flatMap((b) => (b.fact_id !== id ? [b] : text.trim() ? [{ ...b, text }] : []))
        : [...draft.bullets, { fact_id: id, text }],
    });

  return (
    <section className="part">
      <h2>{t("app_cv")}</h2>
      <p>{t(state.by_ai ? "app_cv_ai" : "app_cv_plain")}</p>
      {claimed && <p className="hint">{t("app_check_first")}</p>}
      <details open={claimed || undefined}>
        <summary>{t("app_cv_edit")}</summary>
        <div className="stack">
          {state.headlines.length > 0 && (
            <div className="field">
              <label htmlFor="headline">{t("app_headline")}</label>
              <select
                id="headline"
                value={draft.headline_id}
                onChange={(e) => void save({ headline_id: e.target.value })}
              >
                {state.headlines.map((h) => (
                  <option key={h.id} value={h.id}>
                    {h.text}
                  </option>
                ))}
              </select>
            </div>
          )}
          <TextBox
            label={t("app_summary")}
            rows={5}
            value={draft.summary}
            save={(summary) => void save({ summary })}
          />
          <Claims words={state.unsupported.summary} approve={approve} />
          {state.sections.map((section, n) => (
            <div key={n} className="stack">
              <div>
                <h3>{section.title}</h3>
                <p>{[section.organization, section.dates].filter(Boolean).join(" · ")}</p>
              </div>
              {section.lines.map((line) => {
                const text = shown.get(line.id);
                return (
                  <div key={line.id} className="cv-line">
                    <label className="tick">
                      <input
                        type="checkbox"
                        checked={text !== undefined}
                       
                        onChange={(e) => void setLine(line.id, e.target.checked ? line.original : "")}
                      />
                      <span>{text === undefined ? line.original : t("app_line_shown")}</span>
                    </label>
                    {text !== undefined && (
                      <TextBox
                        label={line.original}
                        hidden
                        rows={2}
                        value={text}
                        save={(value) => void setLine(line.id, value)}
                      />
                    )}
                    {text !== undefined && text !== line.original && (
                      <p className="hint">{t("app_line_original", { text: line.original })}</p>
                    )}
                    <Claims words={state.unsupported[`bullet_${line.id}`]} approve={approve} />
                  </div>
                );
              })}
            </div>
          ))}
          {state.skills.length > 0 && (
            <fieldset>
              <legend>{t("app_skills")}</legend>
              {state.skills.map((skill) => (
                <label key={skill.id} className="tick">
                  <input
                    type="checkbox"
                   
                    checked={draft.skill_ids.includes(skill.id)}
                    onChange={(e) =>
                      void save({
                        skill_ids: e.target.checked
                          ? [...draft.skill_ids, skill.id]
                          : draft.skill_ids.filter((i) => i !== skill.id),
                      })
                    }
                  />
                  <span>{[skill.label, skill.text].filter(Boolean).join(": ")}</span>
                </label>
              ))}
            </fieldset>
          )}
        </div>
      </details>
      {unseen && state.english !== "working" && <p className="hint">{t("app_english_first")}</p>}
      <Downloads id={state.job.id} document="cv" blocked={claimed || unseen} settled={settled} />
    </section>
  );
}
