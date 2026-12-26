/**
 * Where Log in sends you back to (`/login?next=...`). The address comes from the URL, so
 * anyone can write anything there: only a path inside our own site is accepted.
 */

export const HOME = "/projects";

/** `next` if it is a path of this site, else HOME. */
export function safeReturnAddress(next: string | null): string {
  if (!next || !next.startsWith("/")) return HOME;
  const base = "http://site.invalid";
  let url: URL;
  try {
    url = new URL(next, base);
  } catch {
    return HOME;
  }
  const path = url.pathname;
  // "//host" and "/\host" leave the site; so does a path that only *becomes* "//host"
  if (url.origin !== base || path.startsWith("//")) return HOME;
  if (path === "/login" || path === "/signup") return HOME;
  return path + url.search + url.hash;
}
