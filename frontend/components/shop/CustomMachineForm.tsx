"use client";

/**
 * A machine that isn't in the catalogue. Saved as 'user entered': C2P hasn't verified
 * its specs, and Module 4 treats it with a warning. Only the key specs are asked for;
 * which ones depends on whether the type mills, turns or both.
 */

import { useEffect, useState } from "react";

import { describeError, getMachineTypes, type MachineSpecs, type MachineType } from "@/lib/api/shop";

type Field = { key: keyof MachineSpecs; label: string; kind: "int" | "float" | "text" | "bool" };

const COMMON: Field[] = [
  { key: "controller", label: "Controller", kind: "text" },
  { key: "axes", label: "Axes", kind: "int" },
  { key: "spindle_interface", label: "Spindle interface (e.g. BT40, A2-6)", kind: "text" },
  { key: "max_rpm", label: "Max spindle speed (rpm)", kind: "int" },
  { key: "spindle_power_kw", label: "Spindle power (kW)", kind: "float" },
];
const MILLING: Field[] = [
  { key: "x_travel_mm", label: "X travel (mm)", kind: "int" },
  { key: "y_travel_mm", label: "Y travel (mm)", kind: "int" },
  { key: "z_travel_mm", label: "Z travel (mm)", kind: "int" },
  { key: "table_l_mm", label: "Table length (mm)", kind: "int" },
  { key: "table_w_mm", label: "Table width (mm)", kind: "int" },
  { key: "atc_capacity", label: "Tool changer pockets", kind: "int" },
  { key: "max_tool_dia_mm", label: "Max tool Ø (mm)", kind: "int" },
  { key: "through_spindle_coolant", label: "Through-spindle coolant", kind: "bool" },
];
const TURNING: Field[] = [
  { key: "chuck_size_mm", label: "Chuck size (mm)", kind: "int" },
  { key: "max_turning_dia_mm", label: "Max turning Ø (mm)", kind: "int" },
  { key: "max_turning_len_mm", label: "Max turning length (mm)", kind: "int" },
  { key: "bar_capacity_mm", label: "Bar capacity (mm)", kind: "int" },
  { key: "turret_stations", label: "Turret stations", kind: "int" },
  { key: "tool_shank_mm", label: "Tool shank (e.g. 25x25)", kind: "text" },
  { key: "live_tooling", label: "Live tooling", kind: "bool" },
];

function fieldsFor(kind: MachineType["machine_kind"] | undefined): Field[] {
  if (kind === "milling") return [...COMMON, ...MILLING];
  if (kind === "turning") return [...COMMON, ...TURNING];
  if (kind === "both") return [...COMMON, ...MILLING, ...TURNING];
  return COMMON;
}

export default function CustomMachineForm({
  onSubmit,
  onCancel,
}: {
  onSubmit: (body: {
    machine_type: string;
    make?: string;
    model: string;
    qty_owned: number;
    specs: MachineSpecs;
  }) => Promise<void>;
  onCancel: () => void;
}) {
  const [types, setTypes] = useState<MachineType[]>([]);
  const [machineType, setMachineType] = useState("");
  const [make, setMake] = useState("");
  const [model, setModel] = useState("");
  const [qty, setQty] = useState("1");
  const [values, setValues] = useState<Record<string, string | boolean>>({});
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    getMachineTypes().then(setTypes).catch((e) => setError(describeError(e)));
  }, []);

  const selected = types.find((t) => t.machine_type === machineType);
  const fields = fieldsFor(selected?.machine_kind);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const specs: Record<string, string | number | boolean> = {};
    for (const f of fields) {
      const v = values[f.key];
      if (v === undefined || v === "" || (f.kind === "bool" && v === false)) continue;
      if (f.kind === "int" || f.kind === "float") {
        const n = Number(v);
        if (Number.isNaN(n) || (f.kind === "int" && !Number.isInteger(n))) {
          setError(`${f.label}: enter a ${f.kind === "int" ? "whole " : ""}number.`);
          return;
        }
        specs[f.key] = n;
      } else {
        specs[f.key] = v;
      }
    }
    setSaving(true);
    setError(null);
    try {
      await onSubmit({
        machine_type: machineType,
        make: make.trim() || undefined,
        model: model.trim(),
        qty_owned: Number(qty),
        specs: specs as MachineSpecs,
      });
    } catch (err) {
      setError(describeError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-3 border-t border-line bg-canvas/40 p-4 text-sm animate-fade-in">
      <div>
        <h3 className="font-medium text-ink">Add a machine that isn&apos;t in the list</h3>
        <p className="text-xs text-muted">
          Saved as &ldquo;user entered&rdquo;: Rocetri can&apos;t check these specs, so plans that use this
          machine will carry a warning.
        </p>
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        <label className="space-y-1">
          <span className="text-xs text-muted">Machine type *</span>
          <select
            required
            value={machineType}
            onChange={(e) => setMachineType(e.target.value)}
            className="w-full rounded-md border px-2 py-1.5"
          >
            <option value="">Choose…</option>
            {types.map((t) => (
              <option key={t.machine_type} value={t.machine_type}>
                {t.name}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1">
          <span className="text-xs text-muted">How many *</span>
          <input
            type="number"
            min={1}
            required
            value={qty}
            onChange={(e) => setQty(e.target.value)}
            className="w-full rounded-md border px-2 py-1.5"
          />
        </label>
        <label className="space-y-1">
          <span className="text-xs text-muted">Make</span>
          <input value={make} maxLength={100} onChange={(e) => setMake(e.target.value)} className="w-full rounded-md border px-2 py-1.5" />
        </label>
        <label className="space-y-1">
          <span className="text-xs text-muted">Model *</span>
          <input
            required
            value={model}
            maxLength={100}
            onChange={(e) => setModel(e.target.value)}
            className="w-full rounded-md border px-2 py-1.5"
          />
        </label>
      </div>

      {machineType && (
        <fieldset className="grid gap-2 sm:grid-cols-3">
          <legend className="mb-1 text-xs font-medium text-ink/80">Key specs (optional)</legend>
          {fields.map((f) =>
            f.kind === "bool" ? (
              <label key={f.key} className="flex items-center gap-2 text-xs text-ink/80">
                <input
                  type="checkbox"
                  checked={values[f.key] === true}
                  onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.checked }))}
                />
                {f.label}
              </label>
            ) : (
              <label key={f.key} className="space-y-0.5">
                <span className="text-xs text-muted">{f.label}</span>
                <input
                  value={(values[f.key] as string) ?? ""}
                  inputMode={f.kind === "text" ? "text" : "decimal"}
                  onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}
                  className="w-full rounded-md border px-2 py-1"
                />
              </label>
            ),
          )}
        </fieldset>
      )}

      {error && <p className="rounded-md bg-error/[0.07] p-2 text-error">{error}</p>}

      <div className="flex justify-end gap-2">
        <button type="button" onClick={onCancel} className="rounded-md border px-3 py-1.5 hover:bg-white/[0.04]">
          Cancel
        </button>
        <button
          type="submit"
          disabled={saving || !machineType || !model.trim()}
          className="rounded-md bg-accent px-3 py-1.5 font-medium text-white hover:bg-accent-light hover:text-canvas disabled:opacity-40"
        >
          {saving ? "Saving…" : "Add machine"}
        </button>
      </div>
    </form>
  );
}
