/**
 * Drawings uploaded from this browser, kept in localStorage. The backend has no
 * "list drawings" endpoint yet, so this is how the upload page finds them again.
 */

export interface RecentDrawing {
  drawing_id: string;
  file_name: string;
  uploaded_at: string;
}

const KEY = "c2p.recentDrawings";
const MAX = 20;

export function loadRecent(): RecentDrawing[] {
  if (typeof window === "undefined") return [];
  try {
    const parsed = JSON.parse(window.localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function rememberDrawing(entry: RecentDrawing): RecentDrawing[] {
  const list = [entry, ...loadRecent().filter((d) => d.drawing_id !== entry.drawing_id)].slice(0, MAX);
  window.localStorage.setItem(KEY, JSON.stringify(list));
  return list;
}

export function forgetDrawing(id: string): RecentDrawing[] {
  const list = loadRecent().filter((d) => d.drawing_id !== id);
  window.localStorage.setItem(KEY, JSON.stringify(list));
  return list;
}
