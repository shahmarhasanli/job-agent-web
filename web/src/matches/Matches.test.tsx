import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, expect, test, vi } from "vitest";
import type { Item, JobCard, MatchesState, Overview, ScoredJob, Search } from "../api";
import { LanguageProvider, TEXTS } from "../i18n";
import { Matches } from "./Matches";

const en = TEXTS.en;
const SEARCH: Search = { titles: ["AI Engineer"], skills: [], regions: [], workplaces: [], salary: "", wishes: "" };
let state: MatchesState;
let more: JobCard[];
let overview: Overview;
let answers: Record<string, () => Response | void>;
const calls: [string, unknown][] = [];

function job(id: number, change: Partial<JobCard> = {}): JobCard {
  return {
    id,
    title: `Job ${id}`,
    company: "Nordlys",
    locations: ["Oslo", "Bergen", "Paris"],
    workplace: "remote",
    salary: "",
    url: `https://example.com/${id}`,
    relocation: "unstated",
    relocation_quote: "",
    posted_at: null,
    mark: "",
    application: "",
    ...change,
  };
}
function scored(id: number, score: number, change: Partial<ScoredJob> = {}): ScoredJob {
  const rest = { can_apply: "yes" as const, strengths: ["Python"], gaps: ["Go"], concerns: [], closed: false };
  return { ...job(id), score, summary: `Summary ${id}`, outdated: false, ...rest, ...change };
}

beforeEach(() => {
  calls.length = 0;
  answers = {};
  more = [];
  overview = { items: [], ready: 0 };
  state = {
    jobs: [],
    working: false,
    waiting: [],
    left_today: 3,
    problem: "",
    has_profile: true,
    first_time: false,
  };
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${url.replace("/api/matches", "")}`;
    if (key === "GET /api/applications") return new Response(JSON.stringify(overview));
    if (key === "GET ") return new Response(JSON.stringify(state));
    if (key.startsWith("GET /more")) {
      const page = Number(key.split("=")[1]);
      return new Response(JSON.stringify({ jobs: more.slice(page * 20, page * 20 + 20), total: more.length }));
    }
    calls.push([key, init.body ? JSON.parse(init.body as string) : undefined]);
    return answers[key]?.() ?? new Response(null, { status: 204 });
  });
});

function open(search = SEARCH) {
  render(
    <MemoryRouter>
      <LanguageProvider>
        <Routes>
          <Route path="/" element={<Matches search={search} />} />
          <Route path="*" element={<p>Another page</p>} />
        </Routes>
      </LanguageProvider>
    </MemoryRouter>,
  );
  return userEvent.setup();
}
const card = async (id: number) => (await screen.findByRole("heading", { name: `Job ${id}` })).closest("article")!;

test("the first matches start by themselves and appear one by one", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    state = { ...state, first_time: true, left_today: 10 };
    more = [job(1), job(2)];
    answers["POST /find"] = () => void (state = { ...state, working: true });
    open();
    await screen.findByText(en.match_working);
    expect(calls).toEqual([["POST /find", undefined]]);
    state = { ...state, jobs: [scored(1, 91)], first_time: false };
    await vi.advanceTimersByTimeAsync(2100);
    await screen.findByText("Great fit");
    expect(screen.getAllByRole("heading", { name: "Job 1" }).length).toBe(1);
    screen.getByText(en.match_working_more);
    state = { ...state, jobs: [scored(1, 91), scored(2, 40)], working: false };
    more = [];
    await vi.advanceTimersByTimeAsync(2100);
    await screen.findByText("Weaker matches (1)");
    expect(screen.queryByText(en.match_working_more)).toBeNull();
    expect(calls.length).toBe(1);
  } finally {
    vi.useRealTimers();
  }
});

test("matches that wait for the AI appear by themselves", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    state = { ...state, problem: "later" };
    more = [job(1)];
    open();
    expect((await screen.findByText(en.match_problem_later)).getAttribute("role")).toBe("status");
    await card(1); // can be opened meanwhile
    state = { ...state, problem: "", jobs: [scored(1, 91)] };
    await vi.advanceTimersByTimeAsync(20_100);
    await screen.findByText("Great fit");
    expect(screen.queryByText(en.match_problem_later)).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

test.each([
  ["a problem", { problem: "unavailable" }],
  ["work that waits", { problem: "later" }],
  ["no profile", { has_profile: false }],
  ["an earlier visit", { first_time: false }],
  ["no checks left", { left_today: 0 }],
])("nothing starts by itself with %s", async (_, change) => {
  state = { ...state, first_time: true, ...change };
  more = [job(1)];
  open();
  await card(1);
  expect(calls).toEqual([]);
});

test("a match says why and links to the advert", async () => {
  state.jobs = [scored(1, 72, { relocation: "help", relocation_quote: "We sponsor visas." })];
  open();
  const found = within(await card(1));
  found.getByText("Oslo; Bergen and 1 more · Remote");
  found.getByText(en.visa_help);
  found.getByText("We sponsor visas.");
  found.getByText("Go");
  expect(found.getByText("Good fit")).toBeTruthy();
  const link = found.getByRole("link");
  expect([link.getAttribute("href"), link.getAttribute("rel")]).toEqual(["https://example.com/1", "noopener noreferrer"]);
  expect(found.queryByText(en.job_concerns)).toBeNull();
});

test("a job can be saved, hidden and brought back", async () => {
  state.jobs = [scored(1, 72)];
  const user = open();
  answers["PUT /1/mark"] = () => void (state = { ...state, jobs: [scored(1, 72, { mark: "saved" })] });
  await user.click(within(await card(1)).getByRole("button", { name: en.job_save }));
  expect((await screen.findByRole("button", { name: en.job_saved })).getAttribute("aria-pressed")).toBe("true");
  answers["PUT /1/mark"] = () => void (state = { ...state, jobs: [] });
  await user.click(screen.getByRole("button", { name: en.job_hide }));
  await screen.findByText(/“Job 1” is hidden/);
  answers["PUT /1/mark"] = () => void (state = { ...state, jobs: [scored(1, 72)] });
  await user.click(screen.getByRole("button", { name: en.match_undo }));
  await card(1);
  await waitFor(() => expect(screen.queryByText(/is hidden/)).toBeNull());
  expect(calls.map(([, body]) => body)).toEqual([{ mark: "saved" }, { mark: "hidden" }, { mark: "" }]);
});

test("one job can be checked, and more can be shown", async () => {
  more = Array.from({ length: 21 }, (_, n) => job(n + 1));
  answers["POST /2/score"] = () => void (state = { ...state, waiting: [2] });
  const user = open();
  await user.click(await screen.findByRole("button", { name: en.match_show_more }));
  await card(21);
  expect(screen.queryByRole("button", { name: en.match_show_more })).toBeNull();
  await user.click(within(await card(2)).getByRole("button", { name: en.job_check }));
  await within(await card(2)).findByRole("button", { name: en.match_checking });
});

test("without checks the jobs can still be opened", async () => {
  state.left_today = 0;
  state.problem = "person_limit";
  more = [job(1)];
  open();
  const found = within(await card(1));
  found.getByRole("link");
  expect(found.queryByRole("button", { name: en.job_check })).toBeNull();
  screen.getByText(new RegExp(en.match_left_none));
  expect(screen.getByRole("alert").textContent).toBe(en.match_problem_person_limit);
});

test("an empty search and a missing CV are explained", async () => {
  state.has_profile = false;
  open({ ...SEARCH, titles: [] });
  await screen.findByText(en.match_no_titles);
  screen.getByRole("link", { name: en.match_add_cv });
});

test("an application can be prepared from a match and opened again", async () => {
  state.jobs = [scored(1, 72), scored(2, 70, { application: "prepared" })];
  const user = open();
  const link = within(await card(2)).getByRole("link", { name: en.job_application });
  expect(link.getAttribute("href")).toBe("/applications/2");
  await user.click(within(await card(1)).getByRole("button", { name: en.job_prepare }));
  await screen.findByText("Another page");
  expect(calls).toEqual([["POST /api/applications/1/prepare", undefined]]);
});

test("without a CV nothing can be prepared", async () => {
  state.has_profile = false;
  more = [job(1)];
  open();
  expect(within(await card(1)).queryByRole("button", { name: en.job_prepare })).toBeNull();
});

const item = (id: number, change: Partial<Item> = {}): Item => ({
  ...{ job: job(id), closed: false, ready: true, working: false, stage: "", applied_at: null, remind: "" },
  ...change,
});
test.each<[string, Item[], string, string]>([
  ["one is ready", [item(1)], "Your application to Nordlys is ready to send.", "/applications/1"],
  ["two are ready", [item(1), item(2)], "2 applications are ready to send.", "/applications"],
  ["a reminder", [item(3, { stage: "applied", remind: "follow_up" }), item(1)], "Nordlys hasn't replied yet", "/applications/3"],
])("the next step when there's %s", async (_, items, text, link) => {
  overview = { items, ready: items.filter((i) => !i.stage).length };
  open();
  const next = within(await screen.findByRole("region", { name: en.next_title }));
  next.getByText(new RegExp(text));
  expect(next.getByRole("link").getAttribute("href")).toBe(link);
});
