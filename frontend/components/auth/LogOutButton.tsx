"use client";

/** Log out. It asks for nothing else first, so it works when the rest of its page does not. */

import { useState } from "react";

import { ui } from "@/components/ui/design";
import { ErrorIcon } from "@/components/ui/icons";
import { logOut } from "@/lib/api/auth";

export default function LogOutButton() {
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

  return (
    <div className="flex flex-wrap items-center gap-3">
      {failed && (
        <span role="alert" className="flex items-center gap-1.5 text-xs text-error">
          <ErrorIcon /> Could not log out. Try again.
        </span>
      )}
      <button type="button" onClick={leave} disabled={busy} className={ui.secondary}>
        {busy ? "Logging out…" : "Log out"}
      </button>
    </div>
  );
}
