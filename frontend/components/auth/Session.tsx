"use client";

/**
 * Who is logged in, asked from the API once when the app's frame opens (never by reading
 * the cookie: in production the site and the API are on different subdomains). Page content
 * waits for the answer; a logged-out visitor goes to Log in and comes back afterwards.
 * The data itself is protected by the API; this only decides what to show.
 */

import { createContext, useContext, useEffect, useState } from "react";

import { getMe, type User } from "@/lib/api/auth";
import { toLogin } from "@/lib/api/request";

/** undefined: asking. null: nobody. "unknown": the API can't be reached. */
type Session = User | null | undefined | "unknown";

const SessionContext = createContext<Session>(undefined);
const SetUserContext = createContext<(user: User) => void>(() => undefined);

export const useSession = () => useContext(SessionContext);
/** For Profile: the saved details, so the header shows them at once. */
export const useSetUser = () => useContext(SetUserContext);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session>(undefined);

  useEffect(() => {
    // No longer used, so not kept: the name asked for before there were logins, and the
    // browser's own list of uploads (it showed one user's file names to the next).
    localStorage.removeItem("c2p.userName");
    localStorage.removeItem("c2p.recentDrawings");
  }, []);

  useEffect(() => {
    let live = true;
    getMe()
      .then((user) => {
        if (!live) return;
        setSession(user);
        if (!user) toLogin();
      })
      .catch(() => live && setSession("unknown"));
    return () => {
      live = false;
    };
  }, []);

  return (
    <SessionContext.Provider value={session}>
      <SetUserContext.Provider value={setSession}>{children}</SetUserContext.Provider>
    </SessionContext.Provider>
  );
}

/** The page, once we know it isn't a logged-out visitor. With no answer from the API the
 * page still opens, so it can say the backend can't be reached. */
export function RequireLogin({ children }: { children: React.ReactNode }) {
  const session = useSession();
  if (session === undefined || session === null)
    return (
      <p role="status" className="px-8 py-7 text-sm text-muted">
        Checking your login…
      </p>
    );
  return <>{children}</>;
}
