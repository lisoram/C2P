"use client";

/**
 * Stock (raw material) of the part model: the current stock, the last suggestion's status and
 * reason, the fit result from the confirm gate, and three ways to change it: ask for a
 * suggestion, pick a catalogue size, or enter it by hand (user stock). A shape that does not
 * fit the part (block on a round part, round bar on a non-round one) can be acknowledged.
 */

import { useEffect, useState } from "react";

import {
  listStock,
  type GateIssue,
  type Stock,
  type StockCatalogItem,
  type StockSuggestion,
  type Vocabulary,
} from "@/lib/api/partModel";

import { buttonCls, inputCls, num, Panel, Pill, type ApplyPatch } from "./ui";

const STATUS: Record<string, string> = {
  suggested: "Suggested from the catalogue",
  no_stock_fits: "No stock fits",
  not_available: "Only sizes marked not available would fit",
  missing_input: "Cannot suggest yet",
};

function dims(d: Stock["dimensions"] | StockCatalogItem["dimensions"]): string {
  return "diameter" in d ? `Ø${num(d.diameter)} × ${num(d.length)} mm` : `${num(d.x)} × ${num(d.y)} × ${num(d.z)} mm`;
}

export default function StockPanel({
  stock,
  materialCode,
  suggestion,
  issues,
  axisUnclear,
  vocab,
  readOnly,
  onPatch,
  onSuggest,
}: {
  stock: Stock | null;
  materialCode: string | null;
  suggestion: StockSuggestion | null;
  issues: GateIssue[];
  axisUnclear: boolean;
  vocab: Vocabulary;
  readOnly: boolean;
  onPatch: ApplyPatch;
  onSuggest: (allowance?: number) => Promise<void>;
}) {
  const [allowance, setAllowance] = useState("");
  const [mode, setMode] = useState<"none" | "catalogue" | "hand">("none");
  const [catalogue, setCatalogue] = useState<StockCatalogItem[] | null>(null);
  const [hand, setHand] = useState({ shape: "block", x: "", y: "", z: "", diameter: "", length: "", material: "" });

  useEffect(() => {
    if (mode === "catalogue" && catalogue === null) listStock(materialCode ?? undefined).then(setCatalogue).catch(() => setCatalogue([]));
  }, [mode, catalogue, materialCode]);
  useEffect(() => setCatalogue(null), [materialCode]);

  const stockIssues = issues.filter((i) => i.code.startsWith("STOCK_"));
  const shapeIssue = stockIssues.some((i) => i.code === "STOCK_SHAPE_MISMATCH");
  const fit = !stock
    ? null
    : axisUnclear
      ? { tone: "text-amber-700", text: "Fit not checked: pick the turning axis first." }
      : stockIssues.some((i) => ["STOCK_TOO_SMALL", "STOCK_MATERIAL_MISMATCH", "STOCK_SHAPE_MISMATCH"].includes(i.code))
        ? { tone: "text-red-700", text: "Does not pass (see above)." }
        : { tone: "text-green-700", text: "Fits the part (bounding box, strictly larger on every axis)." };

  function pickItem(item: StockCatalogItem) {
    const value: Stock = {
      shape: item.shape,
      dimensions: item.dimensions,
      material_code: item.material_code,
      source: "user",
      shape_acknowledged: false, // a new stock starts unacknowledged
    };
    onPatch([{ op: "add", path: "/stock", value }], "Stock set from the catalogue.").then((ok) => ok && setMode("none"));
  }

  function saveHand() {
    const bar = hand.shape === "round_bar";
    const value: Stock = {
      shape: hand.shape as Stock["shape"],
      dimensions: bar
        ? { diameter: Number(hand.diameter), length: Number(hand.length), unit: "mm" }
        : { x: Number(hand.x), y: Number(hand.y), z: Number(hand.z), unit: "mm" },
      material_code: hand.material || materialCode || "",
      source: "user",
      shape_acknowledged: false,
    };
    onPatch([{ op: "add", path: "/stock", value }], "Stock entered by hand.").then((ok) => ok && setMode("none"));
  }

  return (
    <Panel title="Stock" issues={issues} id="panel-stock">
      {stock ? (
        <div className="space-y-1">
          <div className="font-medium">
            {stock.shape.replace("_", " ")} · {dims(stock.dimensions)}
          </div>
          <div className="flex flex-wrap gap-1">
            <Pill>{stock.material_code}</Pill>
            <Pill>{stock.source === "suggested" ? "suggested" : "user stock"}</Pill>
            {stock.allowance_per_side_mm != null && <Pill>allowance {num(stock.allowance_per_side_mm)} mm/side</Pill>}
          </div>
          {fit && <div className={`text-xs ${fit.tone}`}>{fit.text}</div>}
          {(shapeIssue || stock.shape_acknowledged) && (
            <label className="flex items-center gap-1.5 text-xs">
              <input
                type="checkbox"
                disabled={readOnly}
                checked={!!stock.shape_acknowledged}
                onChange={(e) =>
                  onPatch(
                    [{ op: "add", path: "/stock/shape_acknowledged", value: e.target.checked }],
                    e.target.checked ? "Stock shape acknowledged." : "Stock shape acknowledgement removed.",
                  )
                }
              />
              <span>use this stock shape anyway (acknowledge)</span>
            </label>
          )}
        </div>
      ) : (
        <p className="text-red-700">No stock yet.</p>
      )}

      {suggestion && (
        <div className={`mt-2 rounded border p-2 text-xs ${suggestion.status === "suggested" ? "bg-slate-50" : "border-amber-200 bg-amber-50 text-amber-900"}`}>
          <b>{STATUS[suggestion.status] ?? suggestion.status}</b>
          {suggestion.reason && <div>{suggestion.reason}</div>}
          {suggestion.required_dimensions && <div>Needed: {dims(suggestion.required_dimensions)}</div>}
        </div>
      )}

      {!readOnly && (
        <div className="mt-3 space-y-2 border-t pt-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <button onClick={() => onSuggest(allowance ? Number(allowance) : undefined)} className={buttonCls}>
              Suggest stock
            </button>
            <span className="text-xs text-slate-500">allowance</span>
            <input
              value={allowance}
              onChange={(e) => setAllowance(e.target.value)}
              placeholder="3"
              inputMode="decimal"
              className={`${inputCls} w-14`}
            />
            <span className="text-xs text-slate-500">mm/side</span>
          </div>
          <div className="flex gap-3 text-xs">
            <button onClick={() => setMode(mode === "catalogue" ? "none" : "catalogue")} className="text-blue-700 hover:underline">
              Choose from catalogue
            </button>
            <button onClick={() => setMode(mode === "hand" ? "none" : "hand")} className="text-blue-700 hover:underline">
              Enter by hand
            </button>
          </div>

          {mode === "catalogue" && (
            <div className="max-h-56 overflow-y-auto rounded border">
              {catalogue === null && <p className="p-2 text-xs text-slate-500">Loading…</p>}
              {catalogue?.length === 0 && (
                <p className="p-2 text-xs text-slate-500">No catalogue stock{materialCode ? ` in ${materialCode}` : ""}.</p>
              )}
              <ul className="divide-y text-xs">
                {catalogue?.map((item) => (
                  <li key={item.id} className="flex items-center justify-between gap-2 p-1.5">
                    <span>
                      {item.shape.replace("_", " ")} {dims(item.dimensions)}
                      {!item.available && <span className="ml-1 text-amber-700">(not available)</span>}
                    </span>
                    <button onClick={() => pickItem(item)} className="text-blue-700 hover:underline">Use</button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {mode === "hand" && (
            <div className="space-y-1.5 rounded border p-2 text-xs">
              <div className="flex flex-wrap items-center gap-1.5">
                <select value={hand.shape} onChange={(e) => setHand({ ...hand, shape: e.target.value })} className={inputCls}>
                  <option value="block">block</option>
                  <option value="plate">plate</option>
                  <option value="round_bar">round bar</option>
                </select>
                {(hand.shape === "round_bar" ? (["diameter", "length"] as const) : (["x", "y", "z"] as const)).map((k) => (
                  <label key={k} className="flex items-center gap-1">
                    {k}
                    <input
                      value={hand[k]}
                      onChange={(e) => setHand({ ...hand, [k]: e.target.value })}
                      inputMode="decimal"
                      className={`${inputCls} w-16`}
                    />
                  </label>
                ))}
                <span>mm</span>
              </div>
              <select
                value={hand.material || materialCode || ""}
                onChange={(e) => setHand({ ...hand, material: e.target.value })}
                className={`${inputCls} max-w-full`}
              >
                <option value="">Material…</option>
                {vocab.materials.map((x) => (
                  <option key={x.material_code} value={x.material_code}>
                    {x.common_name} ({x.material_code})
                  </option>
                ))}
              </select>
              <div>
                <button onClick={saveHand} className={buttonCls}>Save stock</button>
              </div>
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}
