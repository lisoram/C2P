/** A project card's last line: "Updated today", "Updated 2 days ago", "Updated last week". */
export function updatedAgo(iso: string, now = new Date()): string {
  const day = (d: Date) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
  const then = new Date(iso);
  const days = Math.round((day(now) - day(then)) / 86_400_000);
  if (days <= 0) return "Updated today";
  if (days === 1) return "Updated yesterday";
  if (days < 7) return `Updated ${days} days ago`;
  if (days < 14) return "Updated last week";
  if (days < 31) return `Updated ${Math.floor(days / 7)} weeks ago`;
  return `Updated on ${then.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}`;
}

/** The table's "Added" column: "23 Dec, 10:12"; with the year when it isn't this one. */
export function addedAt(iso: string, now = new Date()): string {
  const d = new Date(iso);
  const date = d.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: d.getFullYear() === now.getFullYear() ? undefined : "numeric",
  });
  return `${date}, ${d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`;
}
