import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, expect, test, vi } from "vitest";
import type { ApplicationState, Draft, Fact, FormQuestion } from "../api";
import { LanguageProvider, TEXTS } from "../i18n";
import { Application } from "./Application";
import { Applications } from "./Applications";

const en = TEXTS.en;
let state: ApplicationState;
let answers: Record<string, () => Response | void | Promise<Response | void>>;
const calls: [string, unknown][] = [];

const question = (key: string, change: Partial<FormQuestion> = {}): FormQuestion => ({
  ...{ key, label: `Question ${key}?`, required: false, kind: "text", options: [], values: [] },
  ...{ status: "missing", personal: false },
  ...change,
});

beforeEach(() => {
  calls.length = 0;
  answers = {};
  state = {
    job: {
      ...{ id: 7, title: "AI Engineer", company: "Acme", locations: ["Oslo"], workplace: "remote", salary: "" },
      ...{ url: "https://example.com/7", relocation: "unstated", relocation_quote: "", posted_at: null },
      ...{ mark: "", application: "prepared" },
    },
    closed: false,
    working: "",
    problem: "",
    by_ai: true,
    left_this_month: 2,
    draft: {
      headline_id: "h",
      summary: "Short summary",
      skill_ids: ["s"],
      bullets: [{ fact_id: "a", text: "Changed line" }],
      letter: "I build things.",
    },
    outdated: false,
    headlines: [{ id: "h", label: "", text: "AI Engineer" }],
    summary: "Summary",
    skills: [{ id: "s", label: "Languages", text: "Python" }],
    sections: [
      {
        ...{ title: "Developer", organization: "Nordlys", dates: "2021 – Present" },
        lines: [
          { id: "a", original: "Original line" },
          { id: "b", original: "Second line" },
        ],
      },
    ],
    unsupported: {},
    english: "ready",
    english_lines: [],
    letter_to_copy: "Dear Hiring Team,\n\nI build things.",
    questions: [],
    stage: "",
    opened_at: null,
    applied_at: null,
    remind_at: null,
    follow_up: "",
    visa: { message: "Can you help with a visa?", asked_at: null, answer: "", remind_at: null },
  };
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${url.replace("/api/applications/7", "")}`;
    if (key === "GET ") return new Response(JSON.stringify(state));
    if (key === "GET /api/applications") return new Response(JSON.stringify({ items: [], ready: 0 }));
    calls.push([key, init.body ? JSON.parse(init.body as string) : undefined]);
    return (await answers[key]?.()) ?? new Response(null, { status: 204 });
  });
});

function open() {
  const user = userEvent.setup();
  render(
    <MemoryRouter initialEntries={["/applications/7"]}>
      <LanguageProvider>
        <Routes>
          <Route path="/applications" element={<Applications />} />
          <Route path="/applications/:id" element={<Application />} />
        </Routes>
      </LanguageProvider>
    </MemoryRouter>,
  );
  return user;
}
const button = (name: string) => screen.findByRole("button", { name });
const failed = (code: string, status = 409) => new Response(JSON.stringify({ detail: { code } }), { status });

test("the page waits while it is written, then shows it", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    const { draft } = state;
    state = { ...state, working: "prepare", draft: null };
    open();
    await screen.findByText(en.app_working);
    expect(screen.queryByRole("button", { name: en.app_write })).toBeNull();
    state = { ...state, working: "", draft };
    await vi.advanceTimersByTimeAsync(2100);
    await screen.findByRole("heading", { name: en.app_cv });
  } finally {
    vi.useRealTimers();
  }
});

test.each(["later", "rest_later"] as const)("what waits for the AI (%s) comes by itself", async (problem) => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    state = { ...state, by_ai: problem === "rest_later", problem };
    open();
    const text = en[`app_problem_${problem}`];
    expect((await screen.findByText(text)).getAttribute("role")).toBe("status");
    screen.getByRole("heading", { name: en.app_cv }); // usable until then
    state = { ...state, by_ai: true, problem: "" };
    await vi.advanceTimersByTimeAsync(20_100);
    await waitFor(() => expect(screen.queryByText(text)).toBeNull());
  } finally {
    vi.useRealTimers();
  }
});

test("quick edits in two fields are both kept", async () => {
  let release = () => {};
  const slow = new Promise<void>((done) => (release = done));
  answers["PUT /draft"] = () => slow;
  const user = open();
  await user.click(await screen.findByText(en.app_cv_edit));
  await user.type(screen.getByLabelText(en.app_summary), " A");
  await user.type(screen.getByRole("textbox", { name: "Original line" }), " B");
  await user.click(screen.getByRole("checkbox", { name: "Second line" }));
  expect(calls.length).toBe(1); // the next one waits for the first
  release();
  await waitFor(() => expect(calls.length).toBe(3));
  const last = calls[2]![1] as Draft;
  expect(last.summary).toBe("Short summary A");
  expect(last.bullets).toEqual([
    { fact_id: "a", text: "Changed line B" },
    { fact_id: "b", text: "Second line" },
  ]);
});

test("a change that wasn't saved stays on the page", async () => {
  answers["PUT /draft"] = () => failed("x", 500);
  const user = open();
  await user.type(await screen.findByRole("textbox", { name: en.app_letter }), " More");
  await user.tab();
  await screen.findByRole("alert");
  expect((screen.getByRole("textbox", { name: en.app_letter }) as HTMLTextAreaElement).value).toBe(
    "I build things. More",
  );
});

test("claims must be confirmed before downloading", async () => {
  state.unsupported = { letter: ["Kafka"] };
  answers["POST /approve"] = () => void (state = { ...state, unsupported: {} });
  const user = open();
  const download = (await button(en.app_letter_pdf)) as HTMLButtonElement;
  expect(download.disabled).toBe(true);
  expect(((await button(en.app_cv_pdf)) as HTMLButtonElement).disabled).toBe(false);
  screen.getByText(/Kafka/);
  await user.click(await button(en.app_claims_yes));
  await waitFor(() => expect(download.disabled).toBe(false));
  expect(calls).toEqual([["POST /approve", { words: ["Kafka"] }]]);
});

const mine = (id: string, text: string, english: string | null, change: Partial<Fact> = {}): Fact => ({
  ...{ id, parent_id: null, kind: "role", label: "", text, organization: "", start: "", end: "", in_cv: true },
  ...{ english: english === null ? null : { text: english, label: "", start: "", end: "" } },
  ...{ english_ok: false, check_numbers: false, ...change },
});
const disabled = async (name: string) => ((await button(name)) as HTMLButtonElement).disabled;

test("English lines must be confirmed before anything leaves the page", async () => {
  state.english_lines = [mine("r", "Mühasib", "Accountant")];
  answers["POST /api/profile/english/confirm"] = () => void (state = { ...state, english_lines: [] });
  const user = open();
  await screen.findByText("Accountant");
  screen.getByText(en.app_english_first);
  for (const name of [en.app_cv_pdf, en.app_letter_pdf]) expect(await disabled(name)).toBe(true);
  const copies = screen.getAllByRole("button", { name: en.copy, hidden: true }) as HTMLButtonElement[];
  expect(copies.map((b) => b.disabled)).toEqual([true, true]); // the letter and the visa question
  await user.click(await button(en.check_ok));
  await waitFor(() => expect(screen.queryByText("Accountant")).toBeNull());
  for (const name of [en.app_cv_pdf, en.app_letter_pdf]) expect(await disabled(name)).toBe(false);
  expect(calls).toEqual([["POST /api/profile/english/confirm", { ids: ["r"] }]]);
});

test("an English line can be corrected on the application page", async () => {
  state.english_lines = [mine("r", "Mühasib", "Bookkeeper")];
  answers["PUT /api/profile/facts/r/english"] = () => void (state = { ...state, english_lines: [] });
  const user = open();
  await user.click(await button(`${en.guide_edit}: Mühasib`));
  expect(await disabled(en.check_ok)).toBe(true);
  const field = screen.getByLabelText(en.fact_in_english.replace("{field}", en.fact_role));
  await user.clear(field);
  await user.type(field, "Accountant");
  await user.click(await button(en.guide_save));
  await waitFor(() => expect(screen.queryByText(en.app_english)).toBeNull());
  expect(calls.at(-1)![1]).toEqual({ text: "Accountant", label: "", start: "", end: "" });
});

test("without an English version the CV can still be downloaded", async () => {
  state = { ...state, english: "missing", english_lines: [mine("r", "Mühasib", null)] };
  answers["POST /api/profile/english"] = () => void (state = { ...state, english: "working", english_lines: [] });
  const user = open();
  await screen.findByText(en.app_english_missing);
  screen.getByText("Mühasib");
  expect(await disabled(en.app_cv_pdf)).toBe(false);
  await user.click(await button(en.error_retry));
  await screen.findByText(en.app_english_working);
  expect(await disabled(en.app_cv_pdf)).toBe(true);
});

test("a file is downloaded with its name, and trouble is explained", async () => {
  const names: string[] = [];
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    names.push(this.download);
  });
  const headers = { "Content-Disposition": "attachment; filename*=UTF-8''%C6%8Fli-CV.pdf" };
  answers["GET /files/cv.pdf"] = () => new Response("x", { headers });
  answers["GET /files/letter.pdf"] = () => failed("pdf_failed", 422);
  const user = open();
  await user.click(await button(en.app_cv_pdf));
  await waitFor(() => expect(names).toEqual(["Əli-CV.pdf"]));
  await user.click(await button(en.app_letter_pdf));
  await screen.findByText(en.error_pdf_failed);
  click.mockRestore();
});

test("without AI the CV is there as it is, with the reason", async () => {
  state = {
    ...state,
    by_ai: false,
    problem: "month_limit",
    left_this_month: 0,
    draft: { ...state.draft!, letter: "" },
  };
  open();
  await screen.findByText(en.app_problem_month_limit);
  screen.getByText(en.app_cv_plain);
  screen.getByText(en.app_letter_none);
  expect(screen.queryByText(en.app_again)).toBeNull();
});

test("questions can be answered, checked and remembered", async () => {
  state.questions = [
    question("a"),
    question("b", { options: ["Yes", "No"], kind: "single" }),
    question("c", { values: ["I ran Kafka."], status: "check" }),
    question("e", { options: Array.from({ length: 12 }, (_, n) => `Option ${n}`), kind: "single" }),
    question("d", { label: "Your gender?", personal: true }),
  ];
  const user = open();
  await user.type(await screen.findByLabelText("Question a?"), "Rider");
  await user.click(screen.getByRole("radio", { name: "Yes" }));
  await user.click(await button(en.app_claims_yes));
  await user.selectOptions(screen.getByLabelText("Question e?"), "Option 9");
  await user.click(screen.getByLabelText(en.app_remember)); // only where there is an answer
  await waitFor(() => expect(calls.length).toBe(5));
  expect(calls.map(([, body]) => body)).toEqual([
    { values: { a: ["Rider"] }, remember: [] },
    { values: { b: ["Yes"] }, remember: [] },
    { values: { c: ["I ran Kafka."] }, remember: [] },
    { values: { e: ["Option 9"] }, remember: [] },
    { values: { c: ["I ran Kafka."] }, remember: ["c"] },
  ]);
  const own = screen.getByRole("heading", { name: en.app_personal }).parentElement!;
  within(own).getByText("Your gender?");
});

test("from opening the employer's page to applied", async () => {
  answers["POST /reminder"] = () => void (state = { ...state, opened_at: "2026-12-25T10:00:00Z" });
  answers["PUT /stage"] = () =>
    void (state = {
      ...state,
      stage: "applied",
      applied_at: "2026-12-25T10:00:00Z",
      remind_at: "2099-01-04T10:00:00Z",
    });
  const user = open();
  const link = await screen.findByRole("link", { name: en.app_open });
  expect([link.getAttribute("href"), link.getAttribute("rel")]).toEqual([
    "https://example.com/7",
    "noopener noreferrer",
  ]);
  link.addEventListener("click", (e) => e.preventDefault());
  await user.click(link);
  await user.click(await button(en.app_yes_applied));
  expect(((await screen.findByRole("radio", { name: en.stage_applied })) as HTMLInputElement).checked).toBe(true);
  screen.getByText(/We'll remind you here/);
  expect(calls.map(([, body]) => body)).toEqual([{ action: "opened" }, { stage: "applied" }]);
});

test("a due reminder gives a message to send", async () => {
  state = { ...state, stage: "applied", applied_at: "2020-01-01T10:00:00Z", remind_at: "2020-01-11T10:00:00Z" };
  state.follow_up = "Hello again";
  const user = open();
  await screen.findByText("Hello again");
  await user.click(await button(en.app_followed_up));
  expect(calls).toEqual([["POST /reminder", { action: "followed_up" }]]);
});

test("deleting asks first", async () => {
  const user = open();
  await user.click(await button(en.app_delete));
  expect(calls).toEqual([]);
  await user.click(await button(en.app_delete_yes));
  await screen.findByText(en.apps_none);
  expect(calls).toEqual([["DELETE ", undefined]]);
});
