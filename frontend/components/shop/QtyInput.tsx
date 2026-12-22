"use client";

import { useEffect, useState } from "react";

/**
 * A number box that commits on Enter or when it loses focus (not on every keystroke).
 * Escape puts the saved value back.
 */
export default function QtyInput({
  value,
  onCommit,
  disabled,
  min = 1,
  label,
}: {
  value: number;
  onCommit: (value: number) => void;
  disabled?: boolean;
  min?: number;
  label: string;
}) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft(String(value)), [value]);

  function commit() {
    const n = Number(draft);
    if (draft.trim() === "" || !Number.isInteger(n) || n === value) {
      setDraft(String(value));
      return;
    }
    onCommit(n);
  }

  return (
    <input
      type="number"
      aria-label={label}
      min={min}
      value={draft}
      disabled={disabled}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        if (e.key === "Escape") setDraft(String(value));
      }}
      className="w-20 rounded-md border px-2 py-1 text-right text-sm disabled:bg-slate-50"
    />
  );
}
