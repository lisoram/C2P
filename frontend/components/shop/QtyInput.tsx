"use client";

import { useEffect, useRef, useState } from "react";

/**
 * A number box that commits on Enter or when it loses focus (not on every keystroke).
 * Escape puts the saved value back. Leaving the browser tab or window is not "losing focus":
 * nothing half-typed is saved, and a list read again on return does not overwrite it.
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
  const typing = useRef(false); // there is typed text not yet committed or dropped
  useEffect(() => {
    if (!typing.current) setDraft(String(value));
  }, [value]);

  function commit() {
    typing.current = false;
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
      onChange={(e) => {
        typing.current = true;
        setDraft(e.target.value);
      }}
      onBlur={(e) => {
        // the box is still the active element when only the window lost focus
        if (document.activeElement !== e.currentTarget) commit();
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        if (e.key === "Escape") {
          typing.current = false;
          setDraft(String(value));
        }
      }}
      className="w-20 rounded-md border px-2 py-1 text-right text-sm disabled:opacity-50"
    />
  );
}
