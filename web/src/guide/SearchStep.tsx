import { useState, type FormEvent } from "react";
import { api, type Search } from "../api";
import { useI18n, type Text } from "../i18n";
import { Button, Notice, useAction } from "../parts";
import { Field, Title, type StepProps } from "./Guide";

const REGIONS = [
  "home",
  "europe",
  "middle_east",
  "southeast_asia",
  "east_asia",
  "south_asia",
  "north_america",
  "latin_america",
  "africa",
  "oceania",
];
const WORKPLACES = ["remote", "hybrid", "onsite"];
const MAX_TITLES = 12;

export function SearchStep({ state, next }: StepProps) {
  const { t } = useI18n();
  const [search, setSearch] = useState<Search>(state.search);
  const [words, setWords] = useState("");
  const [title, setTitle] = useState("");
  const [filled, setFilled] = useState(false);
  const thinking = useAction();
  const saving = useAction();

  function choices(key: "regions" | "workplaces", all: string[], label: Text, hint: Text) {
    return (
      <fieldset>
        <legend>{t(label)}</legend>
        <p className="hint">{t(hint)}</p>
        <div className="pills">
          {all.map((value) => (
            <label key={value} className="pill">
              <input
                type="checkbox"
                checked={search[key].includes(value)}
                onChange={(e) =>
                  setSearch({
                    ...search,
                    [key]: e.target.checked ? [...search[key], value] : search[key].filter((v) => v !== value),
                  })
                }
              />
              {t(`${key === "regions" ? "region" : "workplace"}_${value}` as Text)}
            </label>
          ))}
        </div>
      </fieldset>
    );
  }

  /** The titles with what is still in the box, so nobody loses a title by forgetting to press Add. */
  function titles(): string[] {
    return [...new Set([...search.titles, title.trim()].filter(Boolean))].slice(0, MAX_TITLES);
  }

  return (
    <>
      <Title title="search_title">{state.search.titles.length > 0 && t("search_text")}</Title>

      <form
        className="ask"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          setFilled(false);
          void thinking.run(async () => {
            setSearch(await api.wishes(words.trim(), { ...search, titles: titles() }));
            setTitle("");
            setFilled(true);
          });
        }}
      >
        <Field label={t("search_words")} hint={t("search_words_example")}>
          {(ids) => (
            <textarea {...ids} rows={3} maxLength={1000} value={words} onChange={(e) => setWords(e.target.value)} />
          )}
        </Field>
        <Button
          type="submit"
          kind="quiet"
          disabled={words.trim().length < 3}
          busy={thinking.busy && t("search_words_busy")}
        >
          {t("search_words_send")}
        </Button>
        {thinking.error && <Notice kind="error">{t(thinking.error)}</Notice>}
        {filled && <Notice kind="good">{t("search_words_done")}</Notice>}
      </form>

      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          void saving.run(async () => {
            await api.saveSearch({ ...search, titles: titles() });
            await next();
          });
        }}
      >
        <fieldset>
          <legend>{t("search_titles")}</legend>
          {search.titles.length > 0 && (
            <ul className="pills">
              {search.titles.map((value) => (
                <li key={value} className="tag">
                  {value}
                  <button
                    type="button"
                    aria-label={t("guide_remove_named", { name: value })}
                    onClick={() => setSearch({ ...search, titles: search.titles.filter((v) => v !== value) })}
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div className="add">
            <input
              aria-label={t("search_titles_add")}
              placeholder={t("search_titles_add")}
              value={title}
              maxLength={100}
              onChange={(e) => setTitle(e.target.value)}
              onKeyDown={(e) => {
                if (e.key !== "Enter" || !title.trim()) return;
                e.preventDefault();
                setSearch({ ...search, titles: titles() });
                setTitle("");
              }}
            />
            <Button
              kind="quiet"
              disabled={!title.trim() || search.titles.length >= MAX_TITLES}
              onClick={() => {
                setSearch({ ...search, titles: titles() });
                setTitle("");
              }}
            >
              {t("guide_add")}
            </Button>
          </div>
        </fieldset>
        {choices("regions", REGIONS, "search_regions", "search_regions_hint")}
        {choices("workplaces", WORKPLACES, "search_workplaces", "search_workplaces_hint")}
        <Field label={t("search_salary")} hint={t("search_salary_hint")}>
          {(ids) => (
            <input
              {...ids}
              value={search.salary}
              maxLength={100}
              onChange={(e) => setSearch({ ...search, salary: e.target.value })}
            />
          )}
        </Field>
        {search.wishes && (
          <Field label={t("search_wishes")}>
            {(ids) => (
              <textarea
                {...ids}
                rows={2}
                maxLength={1000}
                value={search.wishes}
                onChange={(e) => setSearch({ ...search, wishes: e.target.value })}
              />
            )}
          </Field>
        )}
        {saving.error && <Notice kind="error">{t(saving.error)}</Notice>}
        <div className="row">
          <Button type="submit" disabled={thinking.busy} busy={saving.busy && t("loading")}>
            {t("guide_continue")}
          </Button>
          {state.step === "search" && (
            <Button
              kind="link"
              disabled={saving.busy}
              onClick={() =>
                saving.run(async () => {
                  await api.skip("search");
                  await next();
                })
              }
            >
              {t("guide_skip")}
            </Button>
          )}
        </div>
      </form>
    </>
  );
}
