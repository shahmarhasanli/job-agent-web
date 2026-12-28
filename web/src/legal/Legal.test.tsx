import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { beforeEach, expect, test, vi } from "vitest";
import type { AdminOverview, Site } from "../api";
import { App } from "../App";
import { LanguageProvider, TEXTS } from "../i18n";
import { DOCUMENTS } from "./Legal";

const t = TEXTS.en;
let site: Site | null;
let admin: boolean | null; // null: signed out
const overview: AdminOverview = {
  ...{ people: 1200, new_this_week: 5, active_this_week: 9, used_tokens: 250000, limit_tokens: 1000000, people_with_ai: 50 },
  ...{ room_for: 150, ai_runs: 40, ai_failed: 10, minutes_to_matches: null, longest_wait: 17, unread_boards: 3 },
  steps: { cv: 600, search: 300, matches: 240, application: 12, applied: 3 },
  purposes: [
    { purpose: "read_cv", calls: 40, tokens: 200000 },
    { purpose: "brand_new", calls: 1, tokens: 50000 },
  ],
  ...{ open_jobs: 27740, boards: 200, waiting_tasks: 2, worker_ok: false },
  broken_boards: [{ name: "Acme", source: "ashby", problem: "gone" }],
};

beforeEach(() => {
  localStorage.clear();
  window.scrollTo = () => {};
  site = { operator: "Example Ltd", address: "Main Street 1", contact: "help@example.com", reviewed_on: null };
  admin = null;
  vi.stubGlobal("fetch", async (url: string) => {
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (url === "/api/site") return site ? json(site) : json({}, 500);
    if (url === "/api/account")
      return admin === null
        ? json({ detail: { code: "signed_out" } }, 401)
        : json({ email: "a@example.com", name: "", language: "en", admin });
    if (url === "/api/admin") return json(overview);
    return json({ google: false });
  });
});

function open(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <LanguageProvider>
        <App />
      </LanguageProvider>
    </MemoryRouter>,
  );
  return userEvent.setup();
}

test("both languages say the same number of things", () => {
  const shape = (d: (typeof DOCUMENTS)["en"]) =>
    Object.entries(d).map(([name, sections]) => [
      name,
      sections.map((s) => s.map((text) => [text.trim() !== "", ...(text.match(/\{\w+\}/g) ?? []).sort()])),
    ]);
  expect(shape(DOCUMENTS.az)).toEqual(shape(DOCUMENTS.en));
});

test("a draft says so, and names the operator", async () => {
  open("/privacy");
  await screen.findByText(t.legal_draft);
  screen.getByText(/Example Ltd, Main Street 1. Questions and requests: help@example.com/);
});

test("an approved text shows its date", async () => {
  site = { ...site!, reviewed_on: "2027-01-15" };
  open("/terms/");
  await screen.findByText(/In force since/);
  expect(screen.queryByText(t.legal_draft)).toBeNull();
});

test("gaps are visible when the operator isn't known", async () => {
  site = null;
  open("/ai");
  await screen.findByText(new RegExp(`Write to \\[${t.legal_missing}\\]`));
});

test("people can read the terms before they sign in", async () => {
  const user = open("/");
  const form = within((await screen.findByRole("button", { name: t.signin_send })).closest("form")!);
  form.getByRole("link", { name: t.legal_privacy });
  await user.click(form.getByRole("link", { name: t.legal_terms }));
  await screen.findByRole("heading", { name: t.legal_terms });
  await user.click(screen.getByRole("link", { name: t.legal_back }));
  await screen.findByRole("button", { name: t.signin_send });
});

test("the owner sees counts, cost and trouble", async () => {
  admin = true;
  const user = open("/account");
  await user.click(await screen.findByRole("link", { name: t.admin_title }));
  await screen.findByText("250,000 of 1,000,000 tokens");
  screen.getByText("5,000 tokens for each person who used AI");
  expect(screen.getByRole("alert").textContent).toBe(t.admin_worker);
  expect(screen.getByText(t.admin_step_cv).parentElement!.textContent).toMatch(/600.*50%/);
  screen.getByText("Reading CVs (40)");
  screen.getByText("brand_new (1)");
  screen.getByText("Acme (ashby): gone");
  screen.getByText("This month's limit is enough for about 150 more people.");
  expect(screen.getByText(t.admin_failed).parentElement!.textContent).toMatch(/10.*25%/);
  expect(screen.getByText(t.admin_longest).parentElement!.textContent).toMatch(/17 min/);
  expect(screen.getByText(t.admin_to_matches).parentElement!.textContent).toContain(t.admin_too_few);
  expect(screen.getByText(t.admin_unread).parentElement!.textContent).toMatch(/3$/);
});

test("nobody else has a way to the owner's page", async () => {
  admin = false;
  open("/admin");
  await screen.findByRole("heading", { name: t.notfound_title });
});
