"use client";

/**
 * The process sheet's download link. The browser fetches the file itself (with the cookie),
 * so an ended session would show the API's raw error: check first, and go to Log in.
 */

import { getMe } from "@/lib/api/auth";
import { toLogin } from "@/lib/api/request";

export default function SheetLink({
  href,
  children,
  ...rest
}: React.AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) {
  async function open(event: React.MouseEvent<HTMLAnchorElement>) {
    // "open in new tab" and the like stay the browser's own
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const user = await getMe().catch(() => undefined); // no answer: let the browser try
    if (user === null) toLogin();
    else window.location.assign(href);
  }

  return (
    <a href={href} onClick={open} {...rest}>
      {children}
    </a>
  );
}
