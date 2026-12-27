"use client";

/** Create a project (Figma "New project" 5:230). A new project opens empty. */

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { NAME_MAX } from "@/components/projects/RenameDialog";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { ErrorIcon } from "@/components/ui/icons";
import { createProject } from "@/lib/api/projects";
import { ApiError } from "@/lib/api/request";

const DESCRIPTION_MAX = 500; // backend/app/schemas/project.py
const field = `${ui.input} w-full !px-3.5 !py-[13px]`;

export default function NewProjectPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [nameError, setNameError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (!name.trim()) {
      setNameError("Enter a project name.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const project = await createProject(name.trim(), description.trim());
      router.replace(`/projects/${project.project_id}`);
    } catch (err) {
      setBusy(false);
      setError((err as ApiError).message);
    }
  }

  return (
    <div className={ui.page}>
      <main className="px-8 py-8">
        <form
          noValidate
          onSubmit={submit}
          className="mx-auto flex w-full max-w-[560px] flex-col gap-[18px] rounded-2xl border border-line bg-surface p-8"
        >
          <h1 className="font-display text-[28px] font-bold text-ink">New project</h1>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="name" className={ui.label}>
              Project name
            </label>
            <input
              id="name"
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                setNameError(null);
              }}
              maxLength={NAME_MAX}
              autoFocus
              placeholder="For example, Pump assembly"
              aria-invalid={nameError ? true : undefined}
              aria-describedby={nameError ? "name-error" : undefined}
              className={`${field} ${nameError ? "!border-error" : ""}`}
            />
            {nameError && (
              <p id="name-error" role="alert" className="flex items-start gap-1.5 text-[13px] text-error">
                <ErrorIcon className="mt-0.5" />
                {nameError}
              </p>
            )}
          </div>
          <label className="flex flex-col gap-1.5">
            <span className={ui.label}>Description (optional)</span>
            <input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              maxLength={DESCRIPTION_MAX}
              placeholder="What these drawings are for"
              className={field}
            />
          </label>
          {error && <Callout tone="error">{error}</Callout>}
          <div className="flex gap-3">
            <button type="submit" disabled={busy} className={ui.primary}>
              {busy ? "Creating…" : "Create project"}
            </button>
            <Link href="/projects" className={ui.secondary}>
              Cancel
            </Link>
          </div>
        </form>
      </main>
    </div>
  );
}
