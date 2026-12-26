"use client";

/** The right end of the app header: who is logged in, and Log out. */

import { useState } from "react";

import { useSession } from "@/components/auth/Session";
import { ui } from "@/components/ui/design";
import { ErrorIcon } from "@/components/ui/icons";
import { logOut } from "@/lib/api/auth";

export default function UserMenu() {
  const user = useSession();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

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

  if (!user || user === "unknown") return null;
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
