const STYLES: Record<string, string> = {
  uploaded: "bg-info/[0.06] text-accent-light border-info/30",
  extracted: "bg-caution/[0.07] text-caution border-caution/50",
  verified: "bg-ok/[0.06] text-ok border-ok/30",
  failed: "bg-error/[0.07] text-error border-error/50",
  pending: "bg-caution/[0.07] text-caution border-caution/50",
  blocked_missing_fields: "bg-error/[0.07] text-error border-error/50",
  confirmed: "bg-ok/[0.06] text-ok border-ok/30",
};

const LABELS: Record<string, string> = {
  uploaded: "extracting…",
  extracted: "ready to verify",
  blocked_missing_fields: "missing required fields",
};

/** The same states on the dark Figma design (pages already moved to it pass `dark`). */
const DARK_STYLES: Record<string, string> = {
  uploaded: "border-info/40 text-info",
  extracted: "border-caution/50 text-caution",
  verified: "border-ok/40 text-ok",
  failed: "border-error/50 text-error",
  pending: "border-caution/50 text-caution",
  blocked_missing_fields: "border-error/50 text-error",
  confirmed: "border-ok/40 text-ok",
};

export default function StatusBadge({ status, dark = false }: { status: string; dark?: boolean }) {
  const cls = dark
    ? DARK_STYLES[status] ?? "border-line text-muted"
    : STYLES[status] ?? "bg-canvas text-ink/80 border-line";
  return (
    <span className={`inline-block rounded-full border px-2 py-0.5 text-xs font-medium ${cls}`}>
      {LABELS[status] ?? status}
    </span>
  );
}
