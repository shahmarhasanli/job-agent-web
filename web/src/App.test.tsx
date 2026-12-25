import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";
import { LanguageProvider, TEXTS } from "./i18n";

const calls: [string, unknown][] = [];
let answers: Record<string, () => Response>;
let signedIn = false;
const empty = () => new Response(null, { status: 204 });
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const problem = (status: number, code: string) => json({ detail: { code } }, status);

beforeEach(() => {
  calls.length = 0;
  signedIn = false;
  answers = {
    "GET /api/account": () =>
      signedIn ? json({ email: "ana@example.com", name: "", language: "en" }) : problem(401, "signed_out"),
    "GET /api/auth/options": () => json({ google: false }),
    "GET /api/guide": () =>
      json({ step: "cv", problem: "", facts: [], unclear: [], search: {}, questions: [], answers: {} }),
    "POST /api/auth/code": empty,
    "POST /api/auth/code/check": () => ((signedIn = true), empty()),
    "POST /api/auth/sign-out": empty,
    "PATCH /api/account": empty,
    "DELETE /api/account": () => ((signedIn = false), empty()),
  };
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${url}`;
    calls.push([key, init.body ? JSON.parse(init.body as string) : undefined]);
    return answers[key]!();
  });
});

function open(path = "/") {
  render(
    <MemoryRouter initialEntries={[path]}>
      <LanguageProvider>
        <App />
      </LanguageProvider>
    </MemoryRouter>,
  );
  return userEvent.setup();
}

async function toCode(user: ReturnType<typeof open>) {
  await user.type(await screen.findByLabelText("Your email"), " ana@example.com ");
  await user.click(screen.getByRole("button", { name: "Email me a code" }));
  return screen.findByLabelText("Code");
}

test("both languages have the same texts and placeholders", () => {
  const holes = (text: string) => text.match(/\{\w+\}/g) ?? [];
  expect(Object.keys(TEXTS.az)).toEqual(Object.keys(TEXTS.en));
  for (const [key, text] of Object.entries(TEXTS.en)) {
    const other = TEXTS.az[key as keyof typeof TEXTS.az];
    expect(other.trim(), key).not.toBe("");
    expect(holes(other), key).toEqual(holes(text));
  }
});

test("signs in as soon as the sixth digit is typed", async () => {
  const user = open();
  await user.type(await toCode(user), "12 34-56");
  await screen.findByRole("heading", { name: "Add your CV" });
  expect(calls).toContainEqual(["POST /api/auth/code", { email: "ana@example.com", language: "en" }]);
  const checks = calls.filter(([key]) => key.endsWith("/check"));
  expect(checks).toEqual([
    ["POST /api/auth/code/check", { email: "ana@example.com", code: "123456", language: "en" }],
  ]);
});

test("a reload keeps the step where the code is typed, until another email is chosen", async () => {
  await toCode(open());
  cleanup();
  const user = open();
  await screen.findByLabelText("Code");
  screen.getByText(/ana@example\.com/);
  await user.click(screen.getByRole("button", { name: "Use another email" }));
  cleanup();
  open();
  await screen.findByLabelText("Your email");
});

test("a wrong code is explained and can be typed again", async () => {
  const user = open();
  const works = answers["POST /api/auth/code/check"]!;
  answers["POST /api/auth/code/check"] = () => problem(400, "wrong_code");
  const code = await toCode(user);
  await user.type(code, "111111");
  expect((await screen.findByRole("alert")).textContent).toContain("isn't right");
  expect((code as HTMLInputElement).value).toBe("");
  answers["POST /api/auth/code/check"] = works;
  await user.type(code, "111111");
  await screen.findByRole("heading", { name: "Add your CV" });
});

test("sending trouble keeps the address", async () => {
  answers["POST /api/auth/code"] = () => problem(429, "too_many_tries");
  const user = open();
  const email = await screen.findByLabelText<HTMLInputElement>("Your email");
  await user.type(email, "ana@example.com");
  await user.click(screen.getByRole("button", { name: "Email me a code" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Too many tries");
  expect(email.value).toBe("ana@example.com");
});

test("the site is in Azerbaijani after choosing it", async () => {
  const user = open();
  await user.click(await screen.findByRole("button", { name: "Azərbaycanca" }));
  screen.getByRole("heading", { name: TEXTS.az.signin_title });
  expect(document.documentElement.lang).toBe("az");
});

test("Google is offered only when it is set up, and its problems are explained", async () => {
  answers["GET /api/auth/options"] = () => json({ google: true });
  open("/?signin=use_email");
  expect((await screen.findByRole("link", { name: "Continue with Google" })).getAttribute("href")).toBe(
    "/api/auth/google/start",
  );
  expect(screen.getByRole("alert").textContent).toContain("emailed code");
});

test("deleting needs a second yes and says that it is done", async () => {
  signedIn = true;
  const user = open("/account");
  await user.click(await screen.findByRole("button", { name: "Delete my account" }));
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(calls.some(([key]) => key.startsWith("DELETE"))).toBe(false);
  await user.click(screen.getByRole("button", { name: "Delete my account" }));
  await user.click(screen.getByRole("button", { name: "Yes, delete everything" }));
  await screen.findByText(TEXTS.en.account_deleted);
  screen.getByLabelText("Your email");
});

test("a site that can't be reached offers another try", async () => {
  vi.stubGlobal("fetch", () => Promise.reject(new TypeError("no network")));
  open();
  expect((await screen.findByRole("alert")).textContent).toContain("can't reach");
  screen.getByRole("button", { name: "Try again" });
});

test("an unknown address says so", async () => {
  signedIn = true;
  open("/nothing");
  await screen.findByRole("heading", { name: "This page doesn't exist" });
});
