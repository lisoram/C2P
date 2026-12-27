/**
 * The one way the app calls the backend. lib/api.ts and lib/api/*.ts build on it.
 *
 * Every call sends the session cookie. The site and the API must therefore be opened with
 * the same host name (localhost with localhost): the cookie is SameSite=Lax.
 * A 401 NOT_AUTHENTICATED (no session, or it ended) sends the browser to Log in.
 */

import type { components } from "./schema";

export const BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
export const API = `${BASE_URL}/api/v1`;

/** Pages that work without a login: no header or icon bar, and no redirect from them. */
export const AUTH_PATHS = ["/login", "/signup"];

/** Any non-2xx response, carrying the backend's error envelope. */
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

/** Set while logging out (LogOutButton): a 401 from another request meanwhile must not send the
 *  visitor to Log in, as Log out goes to the landing page. */
let loggingOut = false;
export function setLoggingOut(on: boolean) {
  loggingOut = on;
}

/** To Log in, which brings the visitor back to this page afterwards. */
export function toLogin() {
  if (typeof window === "undefined" || loggingOut || AUTH_PATHS.includes(window.location.pathname)) return;
  const here = window.location.pathname + window.location.search;
  window.location.replace(`/login?next=${encodeURIComponent(here)}`);
}

type Options = {
  /** false: a 401 is an answer the caller handles ("who am I?" when nobody is). */
  redirectIfLoggedOut?: boolean;
};

/** The response of a call that worked; anything else is thrown as an ApiError. */
async function send(path: string, init?: RequestInit, { redirectIfLoggedOut = true }: Options = {}) {
  let res: Response;
  try {
    res = await fetch(`${API}${path}`, { cache: "no-store", credentials: "include", ...init });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", `Cannot reach the backend at ${BASE_URL}.`);
  }
  if (res.ok) return res;

  let body: Partial<components["schemas"]["ErrorEnvelope"]> = {};
  try {
    body = await res.json();
  } catch {
    /* not JSON: a proxy or gateway error */
  }
  const err = body.error;
  if (redirectIfLoggedOut && err?.code === "NOT_AUTHENTICATED") toLogin();
  throw new ApiError(
    res.status,
    err?.code ?? `HTTP_${res.status}`,
    err?.message ?? `Request failed with HTTP ${res.status}`,
    err?.details ?? {},
  );
}

export async function request<T>(path: string, init?: RequestInit, options?: Options): Promise<T> {
  const res = await send(path, init, options);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** For an endpoint that answers with a file, not JSON. */
export async function requestBlob(path: string, init?: RequestInit): Promise<Blob> {
  return (await send(path, init)).blob();
}

export function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}
