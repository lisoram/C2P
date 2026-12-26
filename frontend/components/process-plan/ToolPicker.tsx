"use client";

/**
 * Change the tool of one step: the tools the plan's own search finds for it (sized, fitting
 * the setup, best first: the first is what the plan picks now), or any catalogue code typed
 * in. The backend checks the choice and warns; it never refuses a catalogue tool.
 */

import { useEffect, useState } from "react";

import { describeError } from "@/components/part-model/ui";
import { ui } from "@/components/ui/design";
import { WarningIcon } from "@/components/ui/icons";
import { getToolOptions, type PlanStep, type ToolOptions } from "@/lib/api/processPlan";

import { buttonCls, inputCls, StepStatus } from "./parts";

export type ToolChoice = { tool_code: string; partner_code?: string };

export default function ToolPicker({
  drawingId,
  version,
  step,
  busy,
  onPick,
  onCancel,
}: {
  drawingId: string;
  version: number;
  step: PlanStep;
  busy: boolean;
  onPick: (choice: ToolChoice) => void;
  onCancel: () => void;
}) {
  const [options, setOptions] = useState<ToolOptions | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<number | "other">(0);
  const [code, setCode] = useState("");
  const [holder, setHolder] = useState("");

  useEffect(() => {
    getToolOptions(drawingId, version, step.step_key)
      .then((o) => {
        setOptions(o);
        if (o.options.length === 0) setPicked("other");
      })
      .catch((e) => setError(describeError(e)));
  }, [drawingId, version, step.step_key]);

  function submit() {
    if (picked === "other") {
      if (!code.trim()) return;
      onPick({ tool_code: code.trim(), ...(holder.trim() ? { partner_code: holder.trim() } : {}) });
      return;
    }
    const o = options!.options[picked];
    onPick({ tool_code: o.tool.tool_code, ...(o.partner ? { partner_code: o.partner.tool_code } : {}) });
  }

  return (
    <div className="space-y-2 rounded-xl border border-line bg-canvas p-3 text-sm animate-fade-in">
      <div className="font-semibold text-ink">
        Change the tool of step {step.step_no} ({step.operation_name})
      </div>
      {error && <p className="text-error">{error}</p>}
      {!options && !error && <p className="text-muted">Finding tools…</p>}
      {options && (
        <>
          <p className="text-xs text-muted">
            Tool types for this setup:{" "}
            {((options.tool_type_names ?? []).length ? options.tool_type_names ?? [] : options.tool_types).join("; ") || "none"}
            {options.size_mm != null && ` · size ${options.size_mm} mm (${options.size_basis})`}
          </p>
          {(options.problems ?? []).map((p) => (
            <p key={p} className="flex items-start gap-1.5 text-xs text-caution">
              <WarningIcon className="mt-0.5" />
              <span>{p}</span>
            </p>
          ))}
          <div className="max-h-64 overflow-y-auto rounded-lg border border-line bg-surface">
            {options.options.map((o, i) => (
              <label key={`${o.tool.tool_code}+${o.partner?.tool_code ?? ""}`} className="flex cursor-pointer items-start gap-2 border-b border-line px-3 py-1.5 transition-colors duration-200 ease-out hover:bg-line/50">
                <input type="radio" checked={picked === i} onChange={() => setPicked(i)} className="mt-1 accent-accent" />
                <span className="min-w-0 flex-1">
                  <span className="font-mono text-xs">{o.tool.tool_code}</span>
                  {o.partner && <span className="font-mono text-xs text-muted"> + {o.partner.tool_code}</span>}
                  <span className="block truncate text-xs text-muted">
                    {o.tool.type_name ?? o.tool.tool_type} · {o.tool.name}
                    {i === 0 && " · the plan's pick"}
                  </span>
                </span>
                <StepStatus status={o.status} />
              </label>
            ))}
            <label className="flex cursor-pointer flex-wrap items-center gap-2 px-3 py-1.5 transition-colors duration-200 ease-out hover:bg-line/50">
              <input type="radio" checked={picked === "other"} onChange={() => setPicked("other")} className="accent-accent" />
              <span className="text-xs">Other catalogue code</span>
              <input
                value={code}
                onChange={(e) => {
                  setCode(e.target.value);
                  setPicked("other");
                }}
                placeholder="tool code"
                className={`${inputCls} w-56 font-mono text-xs`}
              />
              <input
                value={holder}
                onChange={(e) => {
                  setHolder(e.target.value);
                  setPicked("other");
                }}
                placeholder="holder / insert (optional)"
                className={`${inputCls} w-48 font-mono text-xs`}
              />
            </label>
          </div>
        </>
      )}
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onCancel} className={buttonCls} disabled={busy}>
          Cancel
        </button>
        <button
          type="button"
          onClick={submit}
          disabled={busy || !options || (picked === "other" && !code.trim())}
          className={ui.smallPrimary}
        >
          Change tool
        </button>
      </div>
    </div>
  );
}
