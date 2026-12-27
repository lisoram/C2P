"use client";

import { Fragment, useState } from "react";

import { ui } from "@/components/ui/design";
import type { PatchOperation, ReviewCheck } from "@/lib/api";
import { FIELDS, SECTION_LABELS, hasIds, show, type Section } from "@/lib/fields";

import ItemEditor from "./ItemEditor";
import { askConfirm } from "@/components/ui/ConfirmDialog";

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
          className="text-accent-light hover:underline"
        >
          Use {again.replace(/_/g, " ")}
        </button>
      )}
      {now && (
        <button
          onClick={() => onPatch([{ op: op("symbol_checked"), path: `/gdt/${index}/symbol_checked`, value: now }])}
          className="ml-3 text-accent-light hover:underline"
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
    if (!(await askConfirm(`Delete ${label} from ${SECTION_LABELS[section]}?`))) return;
    await onPatch([{ op: "remove", path: `/${section}/${index}` }]);
  }

  return (
    <section
      id={`section-${section}`}
      className={`scroll-mt-[calc(var(--app-header-h)+1rem)] overflow-hidden ${ui.card}`}
    >
      <header className={ui.cardHead}>
        <h2 className={ui.cardTitle}>
          {SECTION_LABELS[section]} <span className="text-[13px] font-normal text-muted">({items.length})</span>
        </h2>
        {!readOnly && editing === null && (
          <button onClick={() => setEditing("new")} className={ui.headAction}>
            + Add
          </button>
        )}
      </header>

      {editing === "new" && (
        <ItemEditor section={section} item={null} index={null} onSave={onPatch} onCancel={() => setEditing(null)} />
      )}

      {items.length === 0 ? (
        <p className="px-4 py-3 text-sm text-muted">Nothing extracted.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[13px] text-ink">
            <thead className="border-b border-line text-[11px] font-semibold text-muted">
              <tr>
                <th className="px-4 py-2">{withIds ? "id" : "#"}</th>
                {columns.map((c) => (
                  <th key={c.name} className="whitespace-nowrap px-4 py-2">{c.label}</th>
                ))}
                <th className="row-actions px-4 py-2" />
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
                    <tr className={lit ? "bg-info/[0.08]" : blocking ? "bg-error/[0.07]" : itemFlags.length ? "bg-caution/[0.07]" : undefined}>
                      <td className="whitespace-nowrap px-4 py-[11px] align-top font-mono text-xs text-muted">
                        {id}
                        {itemFlags.length > 0 && (
                          <span
                            className={`ml-1 cursor-help ${blocking ? "text-error" : "text-caution"}`}
                            title={itemFlags.map((f) => `${f.code}: ${f.message}`).join("\n")}
                          >
                            ⚑
                          </span>
                        )}
                      </td>
                      {columns.map((c) => (
                        <td key={c.name} className="max-w-xs px-4 py-[11px] align-top">
                          <span className={c.name === "raw_text" ? "font-mono text-xs" : undefined}>
                            {show(item[c.name])}
                          </span>
                        </td>
                      ))}
                      <td className="row-actions whitespace-nowrap px-4 py-[11px] text-right align-top text-[13px]">
                        {!readOnly && editing === null && (
                          <>
                            <button onClick={() => setEditing(index)} className="font-semibold text-ink transition-colors duration-200 ease-out hover:text-accent-light">
                              Edit
                            </button>
                            <button onClick={() => remove(index)} className="ml-3 font-semibold text-ink transition-colors duration-200 ease-out hover:text-error">
                              Delete
                            </button>
                          </>
                        )}
                      </td>
                    </tr>
                    {itemFlags.length > 0 && (
                      <tr className={blocking ? "bg-error/[0.07]" : "bg-caution/[0.07]"}>
                        <td />
                        <td colSpan={columns.length + 1} className="px-4 pb-3 text-xs">
                          {itemFlags.map((f, i) => (
                            <div key={i} className={f.blocking ? "text-error" : "text-caution"}>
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
