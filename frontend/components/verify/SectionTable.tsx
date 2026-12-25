"use client";

import { Fragment, useState } from "react";

import type { PatchOperation, ReviewCheck } from "@/lib/api";
import { FIELDS, SECTION_LABELS, hasIds, show, type Section } from "@/lib/fields";

import ItemEditor from "./ItemEditor";

type Item = Record<string, unknown>;

interface Props {
  section: Section;
  items: Item[];
  flags: Map<string, ReviewCheck[]>; // by item id: checks on the current draft
  highlight: Set<string>;            // "section/index" keys to highlight
  readOnly: boolean;
  onPatch: (operations: PatchOperation[]) => Promise<boolean>;
}

/** A GD&T frame the re-check read differently: take the re-check's read, or keep the symbol
 * as checked on the drawing (stored as symbol_checked; it counts only for that symbol). A
 * read "unknown" offers only the check. */
function SymbolChoice({ item, index, onPatch }: {
  item: Item;
  index: number;
  onPatch: (operations: PatchOperation[]) => Promise<boolean>;
}) {
  // "unknown": the re-check could not read it, so there is no read to take
  const again =
    typeof item.recheck_symbol === "string" && item.recheck_symbol !== "unknown" ? item.recheck_symbol : null;
  const now = typeof item.symbol === "string" ? item.symbol : null;
  const op = (field: string): "add" | "replace" => (field in item ? "replace" : "add");
  return (
    <span className="ml-2 whitespace-nowrap">
      {again && (
        <button
          onClick={() => onPatch([{ op: op("symbol"), path: `/gdt/${index}/symbol`, value: again }])}
          className="text-blue-700 hover:underline"
        >
          Use {again.replace(/_/g, " ")}
        </button>
      )}
      {now && (
        <button
          onClick={() => onPatch([{ op: op("symbol_checked"), path: `/gdt/${index}/symbol_checked`, value: now }])}
          className="ml-3 text-blue-700 hover:underline"
        >
          Keep {now.replace(/_/g, " ")} (checked on the drawing)
        </button>
      )}
    </span>
  );
}

export default function SectionTable({ section, items, flags, highlight, readOnly, onPatch }: Props) {
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const withIds = hasIds(section);

  // Required fields, plus any optional field at least one item uses
  const columns = FIELDS[section].filter(
    (f) => f.required || items.some((it) => it[f.name] !== undefined && it[f.name] !== null),
  );

  async function remove(index: number) {
    const label = withIds ? String(items[index].id) : `item ${index + 1}`;
    if (!window.confirm(`Delete ${label} from ${SECTION_LABELS[section]}?`)) return;
    await onPatch([{ op: "remove", path: `/${section}/${index}` }]);
  }

  return (
    <section id={`section-${section}`} className="overflow-hidden rounded-xl border bg-white shadow-sm">
      <header className="flex items-center justify-between border-b px-4 py-2">
        <h2 className="font-semibold text-slate-900">
          {SECTION_LABELS[section]} <span className="text-sm font-normal text-slate-400">({items.length})</span>
        </h2>
        {!readOnly && editing === null && (
          <button onClick={() => setEditing("new")} className="text-sm text-blue-700 hover:underline">
            + Add
          </button>
        )}
      </header>

      {editing === "new" && (
        <ItemEditor section={section} item={null} index={null} onSave={onPatch} onCancel={() => setEditing(null)} />
      )}

      {items.length === 0 ? (
        <p className="px-4 py-3 text-sm text-slate-400">Nothing extracted.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">{withIds ? "id" : "#"}</th>
                {columns.map((c) => (
                  <th key={c.name} className="whitespace-nowrap px-3 py-2">{c.label}</th>
                ))}
                <th className="px-3 py-2" />
              </tr>
            </thead>
            <tbody className="divide-y">
              {items.map((item, index) => {
                const id = withIds ? String(item.id ?? "") : String(index + 1);
                const itemFlags = withIds ? flags.get(id) ?? [] : [];
                const lit = highlight.has(`${section}/${index}`);
                const blocking = itemFlags.some((f) => f.blocking);
                return (
                  <Fragment key={`${id}-${index}`}>
                    <tr className={lit ? "bg-yellow-50" : blocking ? "bg-red-50/60" : itemFlags.length ? "bg-amber-50/60" : undefined}>
                      <td className="whitespace-nowrap px-3 py-2 font-mono text-xs text-slate-500">
                        {id}
                        {itemFlags.length > 0 && (
                          <span
                            className={`ml-1 cursor-help ${blocking ? "text-red-600" : "text-amber-600"}`}
                            title={itemFlags.map((f) => `${f.code}: ${f.message}`).join("\n")}
                          >
                            ⚑
                          </span>
                        )}
                      </td>
                      {columns.map((c) => (
                        <td key={c.name} className="max-w-xs px-3 py-2 align-top">
                          <span className={c.name === "raw_text" ? "font-mono text-xs" : undefined}>
                            {show(item[c.name])}
                          </span>
                        </td>
                      ))}
                      <td className="whitespace-nowrap px-3 py-2 text-right text-xs">
                        {!readOnly && editing === null && (
                          <>
                            <button onClick={() => setEditing(index)} className="text-blue-700 hover:underline">
                              Edit
                            </button>
                            <button onClick={() => remove(index)} className="ml-3 text-red-600 hover:underline">
                              Delete
                            </button>
                          </>
                        )}
                      </td>
                    </tr>
                    {itemFlags.length > 0 && (
                      <tr className={blocking ? "bg-red-50/60" : "bg-amber-50/60"}>
                        <td />
                        <td colSpan={columns.length + 1} className="px-3 pb-2 text-xs">
                          {itemFlags.map((f, i) => (
                            <div key={i} className={f.blocking ? "text-red-700" : "text-amber-800"}>
                              {f.blocking ? "Must fix: " : "Check: "}{f.message}
                              {f.code === "GDT_SYMBOL_MISMATCH" && !readOnly && editing === null && (
                                <SymbolChoice item={item} index={index} onPatch={onPatch} />
                              )}
                            </div>
                          ))}
                        </td>
                      </tr>
                    )}
                    {editing === index && (
                      <tr>
                        <td colSpan={columns.length + 2} className="p-0">
                          <ItemEditor
                            section={section}
                            item={item}
                            index={index}
                            onSave={onPatch}
                            onCancel={() => setEditing(null)}
                          />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
