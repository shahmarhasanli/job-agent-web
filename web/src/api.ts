import { TEXTS, type Language, type Text } from "./i18n";

export type Account = { email: string; name: string; language: Language };

export type Step = "cv" | "reading" | "check" | "search" | "questions" | "done";
export type Fact = {
  id: string;
  parent_id: string | null;
  kind: string;
  label: string;
  text: string;
  organization: string;
  start: string;
  end: string;
  in_cv: boolean;
};
export type Unclear = { id: string; question: string; fact_id: string | null };
export type Search = {
  titles: string[];
  skills: string[];
  regions: string[];
  workplaces: string[];
  salary: string;
  wishes: string;
};
export type AnswerKey = "work_permit" | "salary";
export type GuideState = {
  step: Step;
  problem: string;
  facts: Fact[];
  unclear: Unclear[];
  search: Search;
  questions: AnswerKey[];
  answers: Partial<Record<AnswerKey, string>>;
};
export type FactChange = Pick<Fact, "text" | "organization" | "start" | "end">;
export type ShortProfile = Record<"name" | "title" | "organization" | "start" | "end" | "location" | "skills", string>;

export type JobCard = {
  id: number;
  title: string;
  company: string;
  locations: string[];
  workplace: string;
  salary: string;
  url: string;
  relocation: "help" | "none" | "unstated";
  relocation_quote: string;
  posted_at: string | null;
  mark: "" | "saved" | "hidden";
};
export type ScoredJob = JobCard & {
  score: number;
  can_apply: "yes" | "no" | "unclear";
  summary: string;
  strengths: string[];
  gaps: string[];
  concerns: string[];
  closed: boolean;
  outdated: boolean;
};
export type MatchesState = {
  jobs: ScoredJob[];
  working: boolean;
  waiting: number[];
  left_today: number;
  problem: string;
  has_profile: boolean;
  first_time: boolean;
};

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
  ) {
    super(code);
  }
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      // The browser itself describes a form with a file.
      headers: body === undefined || body instanceof FormData ? undefined : { "Content-Type": "application/json" },
      body: body === undefined || body instanceof FormData ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "offline");
  }
  if (response.ok) return response;
  const answer = await response.json().catch(() => null);
  throw new ApiError(response.status, answer?.detail?.code ?? "other");
}

export function errorText(error: unknown): Text {
  const key = `error_${error instanceof ApiError ? error.code : "other"}`;
  return key in TEXTS.en ? (key as Text) : "error_other";
}

export const api = {
  account: async (): Promise<Account | null> => {
    try {
      return await (await send("GET", "/account")).json();
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return null;
      throw error;
    }
  },
  options: async (): Promise<{ google: boolean }> => (await send("GET", "/auth/options")).json(),
  sendCode: (email: string, language: Language) => send("POST", "/auth/code", { email, language }),
  checkCode: (email: string, code: string, language: Language) =>
    send("POST", "/auth/code/check", { email, code, language }),
  signOut: () => send("POST", "/auth/sign-out"),
  setLanguage: (language: Language) => send("PATCH", "/account", { language }),
  data: async (): Promise<Blob> => (await send("GET", "/account/data")).blob(),
  deleteAccount: () => send("DELETE", "/account"),

  guide: async (): Promise<GuideState> => (await send("GET", "/guide")).json(),
  sendCv: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return send("POST", "/guide/cv", form);
  },
  sendText: (text: string) => send("POST", "/guide/text", { text }),
  sendShort: (profile: ShortProfile) => send("POST", "/guide/short", profile),
  changeFact: (id: string, change: FactChange) => send("PUT", `/profile/facts/${id}`, change),
  deleteFact: (id: string) => send("DELETE", `/profile/facts/${id}`),
  settleUnclear: (id: string) => send("DELETE", `/guide/unclear/${id}`),
  confirm: () => send("POST", "/guide/confirm"),
  wishes: async (words: string, current: Search): Promise<Search> =>
    (await send("POST", "/guide/wishes", { words, current })).json(),
  saveSearch: (search: Search) => send("PUT", "/guide/search", search),
  saveAnswers: (answers: Partial<Record<AnswerKey, string>>) => send("PUT", "/guide/answers", { answers }),
  matches: async (): Promise<MatchesState> => (await send("GET", "/matches")).json(),
  moreJobs: async (page: number): Promise<{ jobs: JobCard[]; total: number }> =>
    (await send("GET", `/matches/more?page=${page}`)).json(),
  findMatches: () => send("POST", "/matches/find"),
  scoreJob: (id: number) => send("POST", `/matches/${id}/score`),
  markJob: (id: number, mark: JobCard["mark"]) => send("PUT", `/matches/${id}/mark`, { mark }),
  skip: (step: "cv" | "search" | "questions") => send("POST", `/guide/skip/${step}`),
};
