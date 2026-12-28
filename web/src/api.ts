import { TEXTS, type Language, type Text } from "./i18n";

export type Account = { email: string; name: string; language: Language; admin: boolean };

export type Step = "cv" | "reading" | "check" | "search" | "questions" | "done";
export type English = Record<"text" | "label" | "start" | "end", string>;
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
  /** Only when it differs from the person's own words. */
  english: English | null;
  english_ok: boolean;
  /** The English version has other numbers. */
  check_numbers: boolean;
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
  /** "later": the AI doesn't work now, and the site finishes this by itself. The same for matches and applications. */
  problem: string;
  /** The CV isn't in English, and later: it will still be made; missing: it couldn't be made. */
  english: "working" | "later" | "missing" | "ready";
  facts: Fact[];
  unclear: Unclear[];
  search: Search;
  questions: AnswerKey[];
  answers: Partial<Record<AnswerKey, string>>;
  cv_file: { kind: string; saved_at: string } | null;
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
  application: "" | "prepared" | Stage;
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

export type Stage = "" | "applied" | "replied" | "interview" | "offer" | "rejected";
export type Draft = {
  headline_id: string;
  summary: string;
  skill_ids: string[];
  bullets: { fact_id: string; text: string }[];
  letter: string;
};
export type FormQuestion = {
  key: string;
  label: string;
  required: boolean;
  kind: string;
  options: string[];
  values: string[];
  status: "missing" | "check" | "ready";
  personal: boolean;
};
export type ApplicationState = {
  job: JobCard;
  closed: boolean;
  working: "" | "prepare" | "answers";
  problem: string;
  by_ai: boolean;
  left_this_month: number;
  draft: Draft | null;
  outdated: boolean;
  headlines: { id: string; label: string; text: string }[];
  summary: string;
  skills: { id: string; label: string; text: string }[];
  sections: { title: string; organization: string; dates: string; lines: { id: string; original: string }[] }[];
  unsupported: Record<string, string[]>;
  letter_to_copy: string;
  english: "working" | "later" | "missing" | "ready";
  /** To confirm before a download, or without an English version. */
  english_lines: Fact[];
  questions: FormQuestion[];
  stage: Stage;
  opened_at: string | null;
  applied_at: string | null;
  remind_at: string | null;
  follow_up: string;
  visa: { message: string; asked_at: string | null; answer: "" | "help" | "none"; remind_at: string | null };
};
export type Item = {
  job: JobCard;
  closed: boolean;
  ready: boolean;
  working: boolean;
  stage: Stage;
  applied_at: string | null;
  remind: "" | "applied" | "follow_up" | "visa";
};
export type Overview = { items: Item[]; ready: number };

export type Site = { operator: string; address: string; contact: string; reviewed_on: string | null };
export type AdminOverview = {
  people: number;
  new_this_week: number;
  active_this_week: number;
  steps: Record<"cv" | "search" | "matches" | "application" | "applied", number>;
  used_tokens: number;
  limit_tokens: number;
  people_with_ai: number;
  /** How many more people this month's tokens are enough for. */
  room_for: number;
  ai_runs: number;
  ai_failed: number;
  /** From the CV to the first match. null: too few people yet. */
  minutes_to_matches: number | null;
  purposes: { purpose: string; calls: number; tokens: number }[];
  open_jobs: number;
  boards: number;
  unread_boards: number;
  broken_boards: { name: string; source: string; problem: string }[];
  waiting_tasks: number;
  longest_wait: number;
  worker_ok: boolean;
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
  /** `kept` is false when the file is read but couldn't be stored. */
  sendCv: async (file: File): Promise<{ kept: boolean }> => {
    const form = new FormData();
    form.append("file", file);
    return (await send("POST", "/guide/cv", form)).json();
  },
  cv: async (): Promise<Blob> => (await send("GET", "/guide/cv")).blob(),
  readCvAgain: () => send("POST", "/guide/cv/read"),
  deleteCv: () => send("DELETE", "/guide/cv"),
  sendText: (text: string) => send("POST", "/guide/text", { text }),
  sendShort: (profile: ShortProfile) => send("POST", "/guide/short", profile),
  changeFact: (id: string, change: FactChange) => send("PUT", `/profile/facts/${id}`, change),
  deleteFact: (id: string) => send("DELETE", `/profile/facts/${id}`),
  settleUnclear: (id: string) => send("DELETE", `/guide/unclear/${id}`),
  /** `english` names the lines whose English version was on the screen. */
  confirm: (english: string[]) => send("POST", "/guide/confirm", { english }),
  changeEnglish: (id: string, english: English) => send("PUT", `/profile/facts/${id}/english`, english),
  translateAgain: () => send("POST", "/profile/english"),
  confirmEnglish: (ids: string[]) => send("POST", "/profile/english/confirm", { ids }),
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
  site: async (): Promise<Site> => (await send("GET", "/site")).json(),
  admin: async (): Promise<AdminOverview> => (await send("GET", "/admin")).json(),
  applications: async (): Promise<Overview> => (await send("GET", "/applications")).json(),
  application: async (id: number): Promise<ApplicationState> => (await send("GET", `/applications/${id}`)).json(),
  prepare: (id: number) => send("POST", `/applications/${id}/prepare`),
  saveDraft: (id: number, draft: Draft) => send("PUT", `/applications/${id}/draft`, draft),
  approve: (id: number, words: string[]) => send("POST", `/applications/${id}/approve`, { words }),
  pasteQuestions: (id: number, text: string) => send("POST", `/applications/${id}/questions`, { text }),
  saveFormAnswer: (id: number, key: string, values: string[], remember: boolean) =>
    send("PUT", `/applications/${id}/answers`, { values: { [key]: values }, remember: remember ? [key] : [] }),
  answerWithAi: (id: number) => send("POST", `/applications/${id}/answers/ai`),
  setStage: (id: number, stage: Stage) => send("PUT", `/applications/${id}/stage`, { stage }),
  remind: (id: number, action: "opened" | "not_yet" | "followed_up" | "stop") =>
    send("POST", `/applications/${id}/reminder`, { action }),
  visa: (id: number, action: "asked" | "help" | "none" | "stop" | "forget") =>
    send("POST", `/applications/${id}/visa`, { action }),
  deleteApplication: (id: number) => send("DELETE", `/applications/${id}`),
  file: async (id: number, document: "cv" | "letter", form: "pdf" | "docx") => {
    const response = await send("GET", `/applications/${id}/files/${document}.${form}`);
    const name = response.headers.get("Content-Disposition")?.split("filename*=UTF-8''")[1];
    return { name: name ? decodeURIComponent(name) : `${document}.${form}`, blob: await response.blob() };
  },
  skip: (step: "cv" | "search" | "questions") => send("POST", `/guide/skip/${step}`),
};
