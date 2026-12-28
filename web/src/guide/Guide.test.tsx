import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import type { English, Fact, GuideState, Search } from "../api";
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
  const empty = { parent_id: null, label: "", organization: "", start: "", end: "", in_cv: true };
  return { id, kind, text, ...empty, english: null, english_ok: false, check_numbers: false, ...more };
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
  state = {
    step: "cv",
    problem: "",
    english: "ready",
    facts: [],
    unclear: [],
    search: SEARCH,
    questions: [],
    answers: {},
    cv_file: null,
  };
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${url.replace("/api", "")}`;
    if (key === "GET /guide") return new Response(JSON.stringify(state));
    calls.push([
      key,
      init.body instanceof FormData ? init.body.get("file") : init.body && JSON.parse(init.body as string),
    ]);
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

const uploaded = (kept: boolean) => new Response(JSON.stringify({ kept }), { status: 202 });

test("a chosen file is sent, read and then shown", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    answers["POST /guide/cv"] = () => ((state = { ...state, step: "reading" }), uploaded(true));
    open();
    const file = new File(["%PDF-"], "cv.pdf");
    screen.queryByText(en.cv_privacy);
    fireEvent.change(await screen.findByLabelText(en.cv_choose), { target: { files: [file] } });
    await screen.findByRole("heading", { name: en.reading_title });
    expect(calls).toEqual([["POST /guide/cv", expect.any(File)]]);
    state = { ...state, step: "check", facts: FACTS };
    await vi.advanceTimersByTimeAsync(2100);
    await screen.findByRole("heading", { name: en.check_title });
    expect(screen.queryByText(en.file_not_kept)).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

test("someone whose file couldn't be kept is told so", async () => {
  answers["POST /guide/cv"] = () => ((state = { ...state, step: "check", facts: FACTS }), uploaded(false));
  open();
  const file = new File(["%PDF-"], "cv.pdf");
  fireEvent.change(await screen.findByLabelText(en.cv_choose), { target: { files: [file] } });
  await screen.findByRole("heading", { name: en.check_title });
  screen.getByText(en.file_not_kept);
});

const STORED = { kind: "pdf", saved_at: "2026-12-20T10:00:00Z" };

test("the stored file can be downloaded, and trouble is explained", async () => {
  state = { ...state, step: "done", facts: FACTS, cv_file: STORED };
  const names: string[] = [];
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    names.push(this.download);
  });
  answers["GET /guide/cv"] = () => new Response("%PDF-");
  const user = open();
  await user.click(await screen.findByRole("button", { name: en.file_download }));
  await waitFor(() => expect(names).toEqual(["cv.pdf"]));
  click.mockRestore();
  answers["GET /guide/cv"] = () => problem(503, "storage_unavailable");
  await user.click(button(en.file_download));
  expect((await screen.findByRole("alert")).textContent).toBe(en.error_storage_unavailable);
});

test("reading the file again asks first when it replaces a profile", async () => {
  state = { ...state, step: "done", facts: FACTS, cv_file: STORED };
  after("POST /guide/cv/read", { step: "reading" });
  const user = open();
  await user.click(await screen.findByRole("button", { name: en.file_read }));
  screen.getByText(en.file_read_text);
  expect(calls).toEqual([]);
  await user.click(button(en.file_read_yes));
  await screen.findByRole("heading", { name: en.reading_title });
});

test("a file that couldn't be read is still there to try again", async () => {
  state = { ...state, problem: "failed", cv_file: STORED };
  after("POST /guide/cv/read", { step: "reading", problem: "" });
  const user = open();
  await user.click(await screen.findByRole("button", { name: en.file_read }));
  await screen.findByRole("heading", { name: en.reading_title });
});

test("the file is deleted only after a yes, and then a new one can be added", async () => {
  state = { ...state, step: "done", facts: FACTS, cv_file: STORED };
  after("DELETE /guide/cv", { cv_file: null });
  const user = open();
  await user.click(await screen.findByRole("button", { name: en.file_delete }));
  expect(calls).toEqual([]);
  await user.click(button(en.file_delete_yes));
  await screen.findByText(en.file_none);
  await user.click(button(en.file_add));
  await screen.findByRole("heading", { name: en.cv_title });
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

test("a CV that waits for the AI: nobody has to wait, and the page follows by itself", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    state.problem = "later";
    open();
    expect((await screen.findByText(en.problem_later)).getAttribute("role")).toBe("status"); // not an error
    screen.getByLabelText(en.short_job);
    state = { ...state, problem: "", step: "reading" };
    await vi.advanceTimersByTimeAsync(20_100);
    await screen.findByRole("heading", { name: en.reading_title });
  } finally {
    vi.useRealTimers();
  }
});

test("a new CV that waits is mentioned beside the earlier profile", async () => {
  state = { ...state, step: "search", problem: "later" };
  open();
  await screen.findByText(en.new_cv_later);
  screen.getByRole("heading", { name: en.search_title });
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

test("facts that aren't in the CV are pointed out", async () => {
  state = { ...state, step: "check", facts: [...FACTS, fact("5", "skills", "Kubernetes", { in_cv: false })] };
  open();
  const box = (await screen.findByRole("heading", { name: en.check_missing })).parentElement!;
  within(box).getByText("Kubernetes");
  expect(within(box).queryByText("AI Engineer")).toBeNull();
});

test("a CV that matches nowhere isn't listed line by line", async () => {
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

const translated = (id: string, kind: string, text: string, english: Partial<English>, more: Partial<Fact> = {}) =>
  fact(id, kind, text, { english: { text, label: "", start: "", end: "", ...english }, ...more });
const AZ = [
  fact("1", "contact", "Rəşad", { label: "name" }),
  translated(
    "2",
    "role",
    "Mühasib",
    { text: "Accountant", start: "2018", end: "Present" },
    { start: "2018", end: "indi" },
  ),
  translated("3", "bullet", "35 işçi", { text: "350 employees" }, { parent_id: "2", check_numbers: true }),
  fact("4", "skills", "1C, Excel"),
];

test("English lines appear by themselves and are confirmed with the person's own", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    state = {
      ...state,
      step: "check",
      english: "working",
      facts: AZ.map((f) => ({ ...f, english: null, check_numbers: false })),
    };
    open();
    await screen.findByText(en.check_english_working);
    expect(screen.queryByText(en.check_english_title)).toBeNull();
    state = { ...state, english: "ready", facts: AZ };
    await vi.advanceTimersByTimeAsync(2100);
    await screen.findByText(en.check_english_title);
    expect(screen.queryByText(en.check_english_working)).toBeNull();
    expect(screen.getAllByText("Accountant, 2018 – Present")).toHaveLength(2); // under the job, and in the whole list
    expect(screen.getByText(en.check_all).closest("details")!.open).toBe(true);
    within(screen.getByText(en.check_numbers).closest("section")!).getByText("350 employees");
    fireEvent.click(button(en.check_ok));
    await waitFor(() => expect(calls).toEqual([["POST /guide/confirm", { english: ["2", "3"] }]]));
  } finally {
    vi.useRealTimers();
  }
});

test("the English version can be corrected", async () => {
  state = { ...state, step: "check", facts: AZ };
  const user = open();
  await user.click((await screen.findAllByRole("button", { name: `${en.guide_edit}: Mühasib` }))[0]!);
  const field = screen.getByLabelText("Job title in English");
  await user.clear(field);
  await user.type(field, "Senior Accountant");
  await user.click(button(en.guide_save));
  await waitFor(() => expect(calls).toHaveLength(2));
  expect(calls[1]).toEqual([
    "PUT /profile/facts/2/english",
    { text: "Senior Accountant", label: "", start: "2018", end: "Present" },
  ]);
});

test("without AI the English version can be typed or tried again", async () => {
  state = { ...state, step: "check", english: "missing", facts: [fact("2", "role", "Mühasib")] };
  after("POST /profile/english", { english: "working" });
  const user = open();
  await screen.findByText(en.check_english_missing);
  await user.click(screen.getAllByRole("button", { name: `${en.guide_edit}: Mühasib` })[0]!);
  screen.getByLabelText("Job title in English");
  await user.click(button(en.cancel));
  await user.click(button(en.error_retry));
  await screen.findByText(en.check_english_working);
});

test("someone with an English CV sees nothing about it", async () => {
  state = { ...state, step: "check", facts: FACTS };
  const user = open();
  await user.click((await screen.findAllByRole("button", { name: `${en.guide_edit}: AI Engineer` }))[0]!);
  expect(screen.queryByText(/English/)).toBeNull();
  expect(screen.getByText(en.check_all).closest("details")!.open).toBe(false);
});
