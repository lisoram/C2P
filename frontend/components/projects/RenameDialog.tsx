"use client";

/** Rename a project (not in the design): the New project form's name field, in a dialog. */

import { useEffect, useState } from "react";

import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { renameProject, type Project } from "@/lib/api/projects";
import { ApiError } from "@/lib/api/request";

export const NAME_MAX = 100; // the backend's limit (backend/app/schemas/project.py)

export default function RenameDialog({
  project,
  onRenamed,
  onClose,
}: {
  project: Project;
  onRenamed: (project: Project) => void;
  onClose: () => void;
}) {
  const [name, setName] = useState(project.name);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [onClose]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      onRenamed(await renameProject(project.project_id, name.trim()));
    } catch (err) {
      setBusy(false);
      setError((err as ApiError).message);
    }
  }

  return (
    <div className={ui.overlay} role="dialog" aria-modal="true" aria-labelledby="rename-title">
      <form onSubmit={submit} className={`${ui.dialog} !max-w-md`}>
        <h2 id="rename-title" className={ui.dialogTitle}>
          Rename project
        </h2>
        <label className="flex flex-col gap-1.5">
          <span className={ui.label}>Project name</span>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={NAME_MAX}
            autoFocus
            onFocus={(e) => e.target.select()}
            className={`${ui.input} w-full !px-3.5 !py-[13px]`}
          />
        </label>
        {error && <Callout tone="error">{error}</Callout>}
        <div className="flex justify-end gap-3">
          <button type="button" onClick={onClose} className={ui.secondary}>
            Cancel
          </button>
          <button type="submit" disabled={!name.trim() || busy} className={ui.primary}>
            {busy ? "Saving…" : "Save name"}
          </button>
        </div>
      </form>
    </div>
  );
}
