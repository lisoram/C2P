"use client";

/**
 * There are no logins yet: ask "Your name?" once, remember it in localStorage and send
 * it as `updated_by` with every change, so the change log says who did what.
 *
 * `dark` styles it for a page already on the dark Figma design; the other pages keep the
 * light look until they move.
 */

import { useEffect, useState } from "react";

import { ui } from "@/components/ui/design";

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
  dark = false,
}: {
  name: string | null;
  loaded: boolean;
  onSave: (name: string) => void;
  dark?: boolean;
}) {
  const c = dark ? DARK : LIGHT;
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
          className={c.chip}
          title="Your name goes into the change log"
        >
          Editing as <span className={c.chipName}>{name}</span> · change
        </button>
      )}

      {open && (
        <div className={c.overlay}>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (trimmed) submit(trimmed);
            }}
            className={c.form}
          >
            <h2 className={c.title}>Your name?</h2>
            <p className={c.text}>
              Everyone edits the same shared shop. Your name is saved with each change so the
              team can see who changed what. It&apos;s remembered on this computer.
            </p>
            <input
              autoFocus
              value={draft}
              maxLength={50}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="e.g. Prags"
              className={c.input}
            />
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => submit(ANONYMOUS)}
                className={c.skip}
              >
                Continue without a name
              </button>
              <div className="flex gap-2">
                {editing && (
                  <button
                    type="button"
                    onClick={() => setEditing(false)}
                    className={c.cancel}
                  >
                    Cancel
                  </button>
                )}
                <button
                  type="submit"
                  disabled={!trimmed}
                  className={c.save}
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

const LIGHT = {
  chip: "rounded-full border bg-surface px-3 py-1 text-xs text-ink/80 hover:bg-white/[0.04]",
  chipName: "font-medium text-ink",
  overlay: "fixed inset-0 !mt-0 z-50 flex items-center justify-center bg-black/60 p-4",
  form: "w-full max-w-sm space-y-3 rounded-xl bg-surface p-5 shadow-xl",
  title: "text-lg font-semibold text-ink",
  text: "text-sm text-muted",
  input: "w-full rounded-md border px-3 py-2 text-sm",
  skip: "text-xs text-muted hover:underline",
  cancel: "rounded-md border px-3 py-1.5 text-sm hover:bg-white/[0.04]",
  save: "rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white hover:bg-accent-light hover:text-canvas disabled:opacity-40",
};

const DARK = {
  chip: "rounded-full border border-line bg-surface px-3 py-1.5 text-xs text-muted transition-colors duration-200 ease-out hover:border-accent",
  chipName: "font-medium text-ink",
  overlay: ui.overlay,
  form: "w-full max-w-sm space-y-4 rounded-2xl border border-line bg-surface p-6 text-ink shadow-2xl",
  title: ui.dialogTitle,
  text: "text-sm text-muted",
  input: `w-full ${ui.input}`,
  skip: "text-xs text-muted hover:text-ink hover:underline",
  cancel: ui.small,
  save: ui.smallPrimary,
};
