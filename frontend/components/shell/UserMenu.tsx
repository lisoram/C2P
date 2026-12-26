"use client";

/** The right end of the app header: who is logged in, and Log out. */

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { ui } from "@/components/ui/design";
import { ErrorIcon } from "@/components/ui/icons";
import { getMe, logOut, type User } from "@/lib/api/auth";

export default function UserMenu() {
  const pathname = usePathname();
  // undefined: not known (yet, or the backend can't be reached): show nothing
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    getMe()
      .then((u) => live && setUser(u))
      .catch(() => live && setUser(undefined));
    return () => {
      live = false;
    };
  }, [pathname]);

  async function leave() {
    setBusy(true);
    setFailed(false);
    try {
      await logOut();
      window.location.assign("/login"); // a full load: nothing of this user stays on screen
    } catch {
      setBusy(false);
      setFailed(true);
    }
  }

  if (user === undefined) return null;
  if (user === null)
    return (
      <Link href="/login" className={`shrink-0 text-[13px] font-semibold ${ui.link}`}>
        Log in
      </Link>
    );
  return (
    <div className="flex shrink-0 items-center gap-3">
      {failed && (
        <span role="alert" className="flex items-center gap-1.5 text-xs text-error">
          <ErrorIcon /> Could not log out. Try again.
        </span>
      )}
      <span className="max-w-[16rem] truncate text-[13px] font-semibold text-ink" title={user.email}>
        {user.name}
      </span>
      <button type="button" onClick={leave} disabled={busy} className={`${ui.secondary} !px-3 !py-2 !text-[13px]`}>
        {busy ? "Logging out…" : "Log out"}
      </button>
    </div>
  );
}
