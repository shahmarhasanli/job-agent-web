import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import type { Fact, GuideState, Search } from "../api";
import { MemoryRouter } from "react-router";
import { LanguageProvider, TEXTS } from "../i18n";
import { Guide } from "./Guide";

const en = TEXTS.en;
const SEARCH: Search = { titles: [], skills: [], regions: [], workplaces: [], salary: "", wishes: "" };
const calls: [string, unknown][] = [];
let state: GuideState;
let answers: Record<string, () => Response>;

const problem = (status: number, code: string) => new Response(JSON.stringify({ detail: { code } }), { status });
function fact(id: string, kind: string, text: string, more: Partial<Fact> = {}): Fact {
  return { id, kind, text, parent_id: null, label: "", organization: "", start: "", end: "", in_cv: true, ...more };
}
const FACTS = [
  fact("1", "contact", "Lina Berg", { label: "name" }),
  fact("2", "role", "AI Engineer", { organization: "Nordlys", start: "2021", end: "Present" }),
  fact("3", "bullet", "Built a support assistant", { parent_id: "2" }),
  fact("4", "skills", "Python, C#", { label: "Languages" }),
];

beforeEach(() => {
  calls.length = 0;
  answers = {};
  state = { step: "cv", problem: "", facts: [], unclear: [], search: SEARCH, questions: [], answers: {} };
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${url.replace("/api", "")}`;
    if (key === "GET /guide") return new Response(JSON.stringify(state));
    calls.push([key, init.body instanceof FormData ? init.body.get("file") : init.body && JSON.parse(init.body as string)]);
    return answers[key]?.() ?? new Response(null, { status: 204 });
  });
});

function open() {
  render(
    <MemoryRouter>
      <LanguageProvider>
        <Guide done="profile" />
      </LanguageProvider>
    </MemoryRouter>,
  );
  return userEvent.setup();
}
const button = (name: string | RegExp) => screen.getByRole("button", { name });
/** The server moves on once it gets this call. */
function after(call: string, change: Partial<GuideState>) {
  answers[call] = () => ((state = { ...state, ...change }), new Response(null, { status: 204 }));
}

test("a chosen file is sent, read and then shown", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    after("POST /guide/cv", { step: "reading" });
    open();
    const file = new File(["%PDF-"], "cv.pdf");
    screen.queryByText(en.cv_privacy);
    fireEvent.change(await screen.findByLabelText(en.cv_choose), { target: { files: [file] } });
    await screen.findByRole("heading", { name: en.reading_title });
    expect(calls).toEqual([["POST /guide/cv", expect.any(File)]]);
    state = { ...state, step: "check", facts: FACTS };
    await vi.advanceTimersByTimeAsync(2100);
    await screen.findByRole("heading", { name: en.check_title });
  } finally {
    vi.useRealTimers();
  }
});

test("what happens to a CV is said before it is sent", async () => {
  const user = open();
  await screen.findByText(en.cv_privacy);
  await user.click(button(en.cv_way_text));
  screen.getByText(en.cv_privacy);
  await user.click(button(en.cv_way_talk));
  screen.getByText(en.cv_privacy);
  await user.click(button(en.cv_way_short));
  expect(screen.queryByText(en.cv_privacy)).toBeNull(); // nothing goes to AI
});

test("a dropped file is sent, and a wrong one is explained", async () => {
  answers["POST /guide/cv"] = () => problem(400, "file_type");
  open();
  const zone = (await screen.findByText(en.cv_drop)).parentElement!;
  fireEvent.drop(zone, { dataTransfer: { files: [new File(["x"], "cv.exe")] } });
  expect((await screen.findByRole("alert")).textContent).toBe(en.error_file_type);
  screen.getByText(en.cv_drop);
});

test.each(["person_limit", "site_limit", "unavailable"])("without AI (%s) the short form is open", async (code) => {
  state.problem = code;
  after("POST /guide/short", { step: "search", problem: "" });
  const user = open();
  expect((await screen.findByRole("alert")).textContent).toBe(en[`problem_${code}` as keyof typeof en]);
  await user.type(screen.getByLabelText(en.short_job), "AI Engineer");
  await user.click(button(en.guide_continue));
  await screen.findByRole("heading", { name: en.search_title });
  expect(calls[0]![1]).toMatchObject({ title: "AI Engineer", end: "" });
});

test("someone without a CV can write about their work", async () => {
  after("POST /guide/text", { step: "reading" });
  const user = open();
  await user.click(await screen.findByRole("button", { name: en.cv_way_talk }));
  await user.type(screen.getByLabelText(en.cv_talk_label), "I fix computers");
  await user.click(button(en.cv_send_text));
  await screen.findByRole("heading", { name: en.reading_title });
  expect(calls).toEqual([["POST /guide/text", { text: "I fix computers" }]]);
});

test("one button confirms the profile", async () => {
  state = { ...state, step: "check", facts: FACTS };
  after("POST /guide/confirm", { step: "search" });
  const user = open();
  await screen.findByRole("heading", { name: "Lina Berg" });
  expect(screen.queryByText(en.check_missing)).toBeNull();
  await user.click(button(en.check_ok));
  await screen.findByRole("heading", { name: en.search_title });
});

test("an unclear point can be accepted or changed", async () => {
  state = {
    ...state,
    step: "check",
    facts: FACTS,
    unclear: [
      { id: "a", question: "Still at Nordlys?", fact_id: "2" },
      { id: "b", question: "Any schools?", fact_id: null },
    ],
  };
  after("DELETE /guide/unclear/b", { unclear: [state.unclear[0]!] });
  after("DELETE /guide/unclear/a", { unclear: [] });
  const user = open();
  const second = (await screen.findByText("Any schools?")).parentElement!;
  expect(within(second).queryByRole("button", { name: en.check_unclear_fix })).toBeNull();
  await user.click(within(second).getByRole("button", { name: en.check_unclear_ok }));
  await waitFor(() => expect(screen.queryByText("Any schools?")).toBeNull());

  await user.click(button(en.check_unclear_fix));
  const end = screen.getByLabelText(en.fact_end);
  await user.clear(end);
  await user.type(end, "2024");
  await user.click(button(en.guide_save));
  await waitFor(() => expect(screen.queryByText("Still at Nordlys?")).toBeNull());
  expect(calls).toContainEqual([
    "PUT /profile/facts/2",
    { text: "AI Engineer", organization: "Nordlys", start: "2021", end: "2024" },
  ]);
});

test("facts that aren't in the CV are pointed out, and a scan is explained once", async () => {
  state = { ...state, step: "check", facts: [...FACTS, fact("5", "skills", "Kubernetes", { in_cv: false })] };
  open();
  const box = (await screen.findByRole("heading", { name: en.check_missing })).parentElement!;
  within(box).getByText("Kubernetes");
  expect(within(box).queryByText("AI Engineer")).toBeNull();
});

test("a scanned CV isn't listed line by line", async () => {
  state = { ...state, step: "check", facts: FACTS.map((f) => ({ ...f, in_cv: false })) };
  open();
  const box = (await screen.findByRole("heading", { name: en.check_missing })).parentElement!;
  within(box).getByText(en.check_missing_all);
  expect(within(box).queryByRole("button")).toBeNull();
});

test("typed wishes fill in the choices, and nothing is saved before Continue", async () => {
  state = { ...state, step: "search", search: { ...SEARCH, titles: ["AI Engineer"] } };
  const found = { ...SEARCH, titles: ["AI Engineer"], regions: ["europe"], workplaces: ["remote"], salary: "4000 EUR" };
  answers["POST /guide/wishes"] = () => new Response(JSON.stringify(found));
  after("PUT /guide/search", { step: "questions", questions: ["work_permit"] });
  const user = open();
  await user.type(await screen.findByLabelText(en.search_words), "remote in Germany");
  await user.click(button(en.search_words_send));
  await screen.findByText(en.search_words_done);
  expect(screen.getByLabelText<HTMLInputElement>(en.region_europe).checked).toBe(true);
  expect(calls.map(([key]) => key)).toEqual(["POST /guide/wishes"]);

  await user.click(screen.getByLabelText(en.workplace_hybrid));
  await user.type(screen.getByLabelText(en.search_titles_add), "Developer"); // Add isn't pressed
  await user.click(button(en.guide_continue));
  await screen.findByRole("heading", { name: en.questions_title });
  expect(calls[1]).toEqual([
    "PUT /guide/search",
    { ...found, titles: ["AI Engineer", "Developer"], workplaces: ["remote", "hybrid"] },
  ]);
  expect(screen.queryByLabelText(en.question_salary)).toBeNull(); // known already
});

test("without AI the choices still work", async () => {
  state = { ...state, step: "search", search: { ...SEARCH, titles: ["AI Engineer"] } };
  answers["POST /guide/wishes"] = () => problem(503, "ai_unavailable");
  after("PUT /guide/search", { step: "done" });
  const user = open();
  await user.type(await screen.findByLabelText(en.search_words), "remote");
  await user.click(button(en.search_words_send));
  expect((await screen.findByRole("alert")).textContent).toBe(en.error_ai_unavailable);
  await user.click(button("Remove AI Engineer"));
  await user.click(button(en.guide_continue));
  await screen.findByRole("heading", { name: en.done_title });
  expect(calls[1]![1]).toEqual(SEARCH);
});

test("the questions can be left empty, and answers changed later", async () => {
  state = { ...state, step: "questions", questions: ["work_permit"], answers: { salary: "4000 EUR" } };
  after("PUT /guide/answers", { step: "done", questions: [] });
  const user = open();
  await user.click(await screen.findByRole("button", { name: en.questions_finish }));
  await screen.findByRole("heading", { name: en.done_title });
  expect(calls[0]![1]).toEqual({ answers: { work_permit: "" } });

  await user.click(button(`${en.guide_edit}: ${en.done_answers}`));
  expect((await screen.findByLabelText<HTMLInputElement>(en.question_salary)).value).toBe("4000 EUR");
  await user.type(screen.getByLabelText(en.question_work_permit), "Norway");
  await user.click(button(en.questions_finish));
  await screen.findByRole("heading", { name: en.done_title });
  expect(calls[1]![1]).toEqual({ answers: { work_permit: "Norway", salary: "4000 EUR" } });
});

test("someone can go back to their profile and search", async () => {
  state = { ...state, step: "done", facts: FACTS, search: { ...SEARCH, titles: ["AI Engineer"] } };
  const user = open();
  await user.click(await screen.findByRole("button", { name: `${en.guide_edit}: ${en.done_profile}` }));
  await user.click(await screen.findByRole("button", { name: en.check_other }));
  await screen.findByText(en.cv_replace);
  await user.click(button(en.cancel));
  await user.click(await screen.findByRole("button", { name: `${en.guide_edit}: ${en.done_search}` }));
  await screen.findByRole("heading", { name: en.search_title });
  expect(screen.queryByRole("button", { name: en.guide_skip })).toBeNull();
  expect(calls).toEqual([]);
});
