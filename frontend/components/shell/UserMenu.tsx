"use client";

/**
 * The right end of the app header: who is logged in, and the Profile button (the design puts
 * it at the bottom of the icon bar). Log out is on the Profile page.
 */

import Link from "next/link";
import { usePathname } from "next/navigation";

import { useSession } from "@/components/auth/Session";
import { ui } from "@/components/ui/design";

export default function UserMenu() {
  const user = useSession();
  const here = usePathname() === "/profile";

  if (user === null) return null; // on the way to Log in
  return (
    <div className="flex shrink-0 items-center gap-3">
      {user && user !== "unknown" && (
        <span className="max-w-[16rem] truncate text-[13px] font-semibold text-ink" title={user.email}>
          {user.name}
        </span>
      )}
      <Link
        href="/profile"
        aria-current={here ? "page" : undefined}
        className={`${ui.secondary} !gap-1.5 !px-3 !py-2 !text-[13px] ${here ? "!border-accent" : ""}`}
      >
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/rocetri/profile.svg" alt="" />
        Profile
      </Link>
    </div>
  );
}
