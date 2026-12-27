"use client";

/**
 * The version on screen with its name, and the box to name or rename it. Any version can be
 * named, approved and discarded ones too: the name is kept apart from the plan, and is not on
 * the process sheet. An empty box removes the name. Give it key={version}, so a half-typed
 * name never moves to another version.
 */

import { useState } from "react";

import { ui } from "@/components/ui/design";
import { PLAN_NAME_MAX, versionLabel } from "@/lib/api/processPlan";

export default function PlanName({
  version,
  name,
  busy,
  onSave,
}: {
  version: number;
  name: string | null | undefined;
  busy: boolean;
  /** True when it was saved; the box stays open otherwise. */
  onSave: (name: string) => Promise<boolean>;
}) {
  const [draft, setDraft] = useState<string | null>(null); // null: not being edited

  if (draft === null)
    return (
      <>
        <span className="min-w-0 break-words font-semibold text-ink">{versionLabel({ version, name })}</span>
        <button type="button" className={ui.link} disabled={busy} onClick={() => setDraft(name ?? "")}>
          {name ? "Rename" : "Add a name"}
        </button>
      </>
    );

  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={async (e) => {
        e.preventDefault();
        if (await onSave(draft)) setDraft(null);
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") setDraft(null);
      }}
    >
      <span className="font-semibold text-ink">Version {version}</span>
      <input
        autoFocus
        className={ui.input}
        value={draft}
        maxLength={PLAN_NAME_MAX}
        aria-label={`Name of version ${version}`}
        placeholder="A short name"
        onChange={(e) => setDraft(e.target.value)}
      />
      <button type="submit" className={ui.small} disabled={busy}>
        Save name
      </button>
      <button type="button" className={ui.link} onClick={() => setDraft(null)}>
        Cancel
      </button>
    </form>
  );
}
