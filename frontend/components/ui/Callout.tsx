/**
 * A message box on the dark design: an icon, a short label and the text. Warnings are amber,
 * not the brand red, so they never look like a button or the logo.
 */

import { ErrorIcon, InfoIcon, OkIcon, WarningIcon } from "./icons";

export type CalloutTone = "warn" | "info" | "ok" | "error";

const TONES: Record<CalloutTone, { box: string; text: string; label: string; Icon: typeof InfoIcon }> = {
  warn: { box: "border-caution/50 bg-caution/[0.07]", text: "text-caution", label: "Warning", Icon: WarningIcon },
  info: { box: "border-info/30 bg-info/[0.06]", text: "text-info", label: "Note", Icon: InfoIcon },
  ok: { box: "border-ok/30 bg-ok/[0.06]", text: "text-ok", label: "Done", Icon: OkIcon },
  error: { box: "border-error/50 bg-error/[0.07]", text: "text-error", label: "Error", Icon: ErrorIcon },
};

export default function Callout({
  tone,
  label,
  children,
  className = "",
}: {
  tone: CalloutTone;
  /** The word beside the icon; each tone has its own by default. "" shows none. */
  label?: string;
  children: React.ReactNode;
  className?: string;
}) {
  const t = TONES[tone];
  const word = label ?? t.label;
  return (
    <div
      role={tone === "error" || tone === "warn" ? "alert" : "status"}
      className={`flex gap-2.5 rounded-[10px] border px-4 py-3 text-sm text-ink animate-fade-in ${t.box} ${className}`}
    >
      <t.Icon className={`mt-0.5 text-base ${t.text}`} />
      <div className="min-w-0 flex-1">
        {word && <span className={`mr-1.5 font-semibold ${t.text}`}>{word}:</span>}
        {children}
      </div>
    </div>
  );
}
