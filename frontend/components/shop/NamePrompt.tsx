"use client";

/**
 * There are no logins yet: ask "Your name?" once, remember it in localStorage and send
 * it as `updated_by` with every change, so the change log says who did what.
 */

import { useEffect, useState } from "react";

const KEY = "c2p.userName";
export const ANONYMOUS = "anonymous";

/** [name or null when not asked yet, setter, loaded from storage] */
export function useUserName(): [string | null, (name: string) => void, boolean] {
  const [name, setName] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    setName(localStorage.getItem(KEY));
    setLoaded(true);
  }, []);

  function save(value: string) {
    localStorage.setItem(KEY, value);
    setName(value);
  }
  return [name, save, loaded];
}

export default function NamePrompt({
  name,
  loaded,
  onSave,
}: {
  name: string | null;
  loaded: boolean;
  onSave: (name: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const open = loaded && (name === null || editing);
  const trimmed = draft.trim();

  function submit(value: string) {
    onSave(value);
    setEditing(false);
  }

  return (
    <>
      {loaded && name !== null && (
        <button
          onClick={() => {
            setDraft(name === ANONYMOUS ? "" : name);
            setEditing(true);
          }}
          className="rounded-full border bg-white px-3 py-1 text-xs text-slate-600 hover:bg-slate-50"
          title="Your name goes into the change log"
        >
          Editing as <span className="font-medium text-slate-900">{name}</span> · change
        </button>
      )}

      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (trimmed) submit(trimmed);
            }}
            className="w-full max-w-sm space-y-3 rounded-xl bg-white p-5 shadow-xl"
          >
            <h2 className="text-lg font-semibold text-slate-900">Your name?</h2>
            <p className="text-sm text-slate-500">
              Everyone edits the same shared shop. Your name is saved with each change so the
              team can see who changed what. It&apos;s remembered on this computer.
            </p>
            <input
              autoFocus
              value={draft}
              maxLength={50}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="e.g. Prags"
              className="w-full rounded-md border px-3 py-2 text-sm"
            />
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => submit(ANONYMOUS)}
                className="text-xs text-slate-500 hover:underline"
              >
                Continue without a name
              </button>
              <div className="flex gap-2">
                {editing && (
                  <button
                    type="button"
                    onClick={() => setEditing(false)}
                    className="rounded-md border px-3 py-1.5 text-sm hover:bg-slate-50"
                  >
                    Cancel
                  </button>
                )}
                <button
                  type="submit"
                  disabled={!trimmed}
                  className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-40"
                >
                  Save
                </button>
              </div>
            </div>
          </form>
        </div>
      )}
    </>
  );
}
