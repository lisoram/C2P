import { WarningIcon } from "@/components/ui/icons";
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
    <details
      className="group rounded-[10px] border border-caution/50 bg-caution/[0.07] px-4 py-3 text-sm text-ink animate-fade-in"
      open={warnings.length <= 5}
    >
      <summary className="flex cursor-pointer list-none items-center gap-2 [&::-webkit-details-marker]:hidden">
        <WarningIcon className="text-base text-caution" />
        <span className="font-semibold text-caution">Warning:</span>
        <span>
          {warnings.length} warning{warnings.length === 1 ? "" : "s"} about what the shop owns
        </span>
        <span className="ml-auto text-xs text-muted group-open:hidden">Show</span>
        <span className="ml-auto hidden text-xs text-muted group-open:inline">Hide</span>
      </summary>
      <ul className="mt-2 space-y-1.5 pl-6">
        {warnings.map((w) => (
          <li key={`${w.warning}:${w.tool_code}`} className="flex flex-wrap items-baseline gap-x-2">
            <span className="rounded border border-caution/40 px-1.5 py-0.5 text-xs font-semibold text-caution">{TITLES[w.warning]}</span>
            <button
              onClick={() => onOpenTool(w.tool_code)}
              className="font-mono text-xs font-medium text-accent-light transition-colors duration-200 ease-out hover:underline"
            >
              {w.tool_code}
            </button>
            <span className="text-ink/85">{w.message}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}
