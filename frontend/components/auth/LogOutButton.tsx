"use client";

/** Log out. It asks for nothing else first, so it works when the rest of its page does not.
 *  Afterwards: the landing page, with a full load (nothing of this user stays on screen). */

import { useState } from "react";

import { ui } from "@/components/ui/design";
import { ErrorIcon } from "@/components/ui/icons";
import { logOut } from "@/lib/api/auth";
import { setLoggingOut } from "@/lib/api/request";

export default function LogOutButton() {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  async function leave() {
    setBusy(true);
    setFailed(false);
    setLoggingOut(true); // a 401 from another request meanwhile does not go to Log in
    try {
      await logOut();
      window.location.assign("/");
    } catch {
      setLoggingOut(false);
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
