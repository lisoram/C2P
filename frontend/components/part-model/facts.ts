/**
 * The verified facts a part model is built from (the confirmed verification snapshot),
 * looked up by ref ("dimensions[3]") to show what a feature or an unassigned fact says.
 */

export type Facts = Record<string, unknown>;

export function factAt(facts: Facts | null, ref: string): Record<string, unknown> | null {
  const m = /^([a-z_]+)\[(\d+)\]$/.exec(ref);
  if (!facts || !m) return null;
  const list = facts[m[1]];
  if (!Array.isArray(list)) return null;
  const item = list[Number(m[2])];
  return item && typeof item === "object" ? (item as Record<string, unknown>) : null;
}

/** Short text for a fact: its drawing text, or its main values. */
export function factText(facts: Facts | null, ref: string): string {
  const f = factAt(facts, ref);
  if (!f) return "";
  const raw = typeof f.raw_text === "string" && f.raw_text.trim() ? f.raw_text.trim() : null;
  if (raw) return raw.length > 90 ? `${raw.slice(0, 90)}…` : raw;
  const bits = Object.entries(f)
    .filter(([k, v]) => v != null && v !== "" && !["id", "box_2d", "confidence"].includes(k) && typeof v !== "object")
    .slice(0, 4)
    .map(([k, v]) => `${k}: ${v}`);
  return bits.join(", ");
}

export function allRefs(facts: Facts | null): string[] {
  if (!facts) return [];
  const out: string[] = [];
  for (const [section, list] of Object.entries(facts)) {
    if (Array.isArray(list)) list.forEach((_, i) => out.push(`${section}[${i}]`));
  }
  return out;
}
