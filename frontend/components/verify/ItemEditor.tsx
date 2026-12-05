"use client";

/**
 * Form for one item of a section, with every schema field. Works out the JSON
 * Patch operations for the change itself, so the page only sends them.
 */

import { useState } from "react";

import type { PatchOperation } from "@/lib/api";
import { FIELDS, parse, toInput, type FieldSpec, type Section } from "@/lib/fields";

type Item = Record<string, unknown>;

interface Props {
  section: Section;
  item: Item | null;   // null: a new item
  index: number | null;
  onSave: (operations: PatchOperation[]) => Promise<boolean>;
  onCancel: () => void;
}

function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

export default function ItemEditor({ section, item, index, onSave, onCancel }: Props) {
  const fields = FIELDS[section];
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(fields.map((f) => [f.name, toInput(f, item?.[f.name])])),
  );
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  function operations(): PatchOperation[] {
    const parsed: Record<string, unknown> = {};
    for (const f of fields) {
      const v = parse(f, values[f.name] ?? "");
      if (v === undefined && f.required) throw new Error(`${f.label} is required`);
      parsed[f.name] = v;
    }

    if (item === null) {
      const value = Object.fromEntries(Object.entries(parsed).filter(([, v]) => v !== undefined));
      return [{ op: "add", path: `/${section}/-`, value }];
    }

    const ops: PatchOperation[] = [];
    for (const f of fields) {
      const next = parsed[f.name];
      const prev = item[f.name];
      const path = `/${section}/${index}/${f.name}`;
      if (next === undefined) {
        // An explicit null unsets an optional field
        if (prev !== undefined && prev !== null) ops.push({ op: "replace", path, value: null });
      } else if (!same(next, prev)) {
        ops.push({ op: f.name in item ? "replace" : "add", path, value: next });
      }
    }
    return ops;
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    let ops: PatchOperation[];
    try {
      ops = operations();
    } catch (err) {
      setError((err as Error).message);
      return;
    }
    if (ops.length === 0) {
      onCancel();
      return;
    }
    setSaving(true);
    const ok = await onSave(ops);
    setSaving(false);
    if (ok) onCancel();
  }

  return (
    <form onSubmit={save} className="space-y-3 bg-slate-50 p-4">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {fields.map((f) => (
          <label key={f.name} className="block text-xs">
            <span className="font-medium text-slate-600">
              {f.label}
              {f.required && <span className="text-red-600"> *</span>}
            </span>
            <FieldInput
              field={f}
              value={values[f.name] ?? ""}
              onChange={(v) => setValues((s) => ({ ...s, [f.name]: v }))}
            />
            {f.description && <span className="mt-0.5 block text-[11px] text-slate-400">{f.description}</span>}
          </label>
        ))}
      </div>
      {section !== "metadata" && section !== "notes" && section !== "unclassified" && (
        <p className="text-[11px] text-slate-500">
          raw text is the callout as read from the drawing. Changing a value does not change it.
        </p>
      )}
      {error && <p className="text-sm text-red-700">{error}</p>}
      <div className="flex gap-2">
        <button
          disabled={saving}
          className="rounded-md bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-500 disabled:opacity-50"
        >
          {saving ? "Saving…" : item ? "Save changes" : "Add item"}
        </button>
        <button type="button" onClick={onCancel} className="rounded-md border px-3 py-1.5 text-sm hover:bg-white">
          Cancel
        </button>
      </div>
    </form>
  );
}

function FieldInput({ field, value, onChange }: {
  field: FieldSpec;
  value: string;
  onChange: (v: string) => void;
}) {
  const cls = "mt-1 block w-full rounded-md border bg-white px-2 py-1 text-sm";
  if (field.kind === "enum" || field.kind === "boolean") {
    const options = field.kind === "boolean" ? ["true", "false"] : field.options;
    return (
      <select value={value} onChange={(e) => onChange(e.target.value)} className={cls}>
        {(!field.required || value === "") && <option value="">{field.required ? "choose…" : "(not set)"}</option>}
        {options.map((o) => (
          <option key={o} value={o}>{field.kind === "boolean" ? (o === "true" ? "yes" : "no") : o}</option>
        ))}
      </select>
    );
  }
  return (
    <input
      value={value}
      onChange={(e) => onChange(e.target.value)}
      inputMode={field.kind === "number" || field.kind === "integer" ? "decimal" : undefined}
      placeholder={field.kind === "string_list" ? "comma-separated, e.g. A, B" : undefined}
      className={cls}
    />
  );
}
