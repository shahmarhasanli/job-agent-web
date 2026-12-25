import type { Language, Text } from "./i18n";

export type Account = { email: string; name: string; language: Language };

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
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "offline");
  }
  if (response.ok) return response;
  const answer = await response.json().catch(() => null);
  throw new ApiError(response.status, answer?.detail?.code ?? "other");
}

const KNOWN = ["wrong_code", "too_many_tries", "email_failed", "invalid", "offline"];

export function errorText(error: unknown): Text {
  const code = error instanceof ApiError ? error.code : "";
  return (KNOWN.includes(code) ? `error_${code}` : "error_other") as Text;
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
};
