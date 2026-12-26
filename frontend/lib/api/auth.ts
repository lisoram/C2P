/** Accounts and login: /api/v1/auth. */

import { ApiError, json, request } from "./request";
import type { components } from "./schema";

export type User = components["schemas"]["UserOut"];

export function signUp(name: string, email: string, password: string): Promise<User> {
  return request("/auth/signup", json("POST", { name, email, password }));
}

export function logIn(email: string, password: string): Promise<User> {
  return request("/auth/login", json("POST", { email, password }));
}

export type AccountChanges = components["schemas"]["AccountUpdate"];

/** Changes only what is sent. A new email needs `current_password`. */
export function updateMe(changes: AccountChanges): Promise<User> {
  return request("/auth/me", json("PATCH", changes));
}

/** Resolves too when the session had already ended. */
export async function logOut(): Promise<void> {
  try {
    await request("/auth/logout", { method: "POST" }, { redirectIfLoggedOut: false });
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 401)) throw e;
  }
}

/** The logged-in user, or null when nobody is. */
export async function getMe(): Promise<User | null> {
  try {
    return await request<User>("/auth/me", undefined, { redirectIfLoggedOut: false });
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null;
    throw e;
  }
}
