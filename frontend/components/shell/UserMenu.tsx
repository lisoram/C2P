"use client";

/**
 * The right end of the top bar: the user's name and a round profile button with the first letter
 * of the name, one link to Profile (Log out is there). While the user is not known yet, or the
 * server can't be reached, the circle still shows (with the profile icon), so Log out can always
 * be reached.
 */

import Link from "next/link";
import { usePathname } from "next/navigation";

import { useSession } from "@/components/auth/Session";

export default function UserMenu() {
  const user = useSession();
  const here = usePathname() === "/profile";

  if (user === null) return null; // on the way to Log in
  const known = user && user !== "unknown" ? user : null;
  return (
    <Link
      href="/profile"
      aria-current={here ? "page" : undefined}
      aria-label={known ? `Profile: ${known.name}` : "Profile"}
      title={known?.email}
      className="group flex min-w-0 shrink-0 items-center gap-3 rounded-full focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light"
    >
      {known && (
        <span className="max-w-[16rem] truncate text-[13px] font-semibold text-ink transition-colors duration-200 ease-out group-hover:text-white">
          {known.name}
        </span>
      )}
      <span
        aria-hidden
        className={`flex size-[42px] shrink-0 items-center justify-center rounded-full border bg-bar-avatar text-[15px] font-semibold text-ink transition-colors duration-200 ease-out ${
          here ? "border-accent" : "border-bar-line group-hover:border-muted"
        }`}
      >
        {known?.name.trim() ? (
          known.name.trim()[0].toUpperCase()
        ) : (
          // eslint-disable-next-line @next/next/no-img-element
          <img src="/rocetri/profile.svg" alt="" />
        )}
      </span>
    </Link>
  );
}
