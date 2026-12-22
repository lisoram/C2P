import type { ShopWarning } from "@/lib/api/shop";

const TITLES: Record<ShopWarning["warning"], string> = {
  insert_without_holder: "Insert with no holder",
  holder_without_insert: "Holder with no insert",
  no_machine_for_tool: "No machine for this tool",
};

/** The /warnings rows; each tool opens its detail (where the missing partner can be added). */
export default function WarningsBanner({
  warnings,
  onOpenTool,
}: {
  warnings: ShopWarning[];
  onOpenTool: (toolCode: string) => void;
}) {
  if (warnings.length === 0) return null;
  return (
    <details className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm" open={warnings.length <= 5}>
      <summary className="cursor-pointer font-medium text-amber-900">
        {warnings.length} warning{warnings.length === 1 ? "" : "s"} about what the shop owns
      </summary>
      <ul className="mt-2 space-y-1">
        {warnings.map((w) => (
          <li key={`${w.warning}:${w.tool_code}`} className="flex flex-wrap items-baseline gap-x-2 text-amber-900">
            <span className="rounded bg-amber-100 px-1.5 py-0.5 text-xs font-medium">{TITLES[w.warning]}</span>
            <button onClick={() => onOpenTool(w.tool_code)} className="font-medium text-blue-700 hover:underline">
              {w.tool_code}
            </button>
            <span className="text-amber-800">{w.message}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}
