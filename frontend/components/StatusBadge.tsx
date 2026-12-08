const STYLES: Record<string, string> = {
  uploaded: "bg-blue-50 text-blue-700 border-blue-200",
  extracted: "bg-amber-50 text-amber-800 border-amber-200",
  verified: "bg-green-50 text-green-800 border-green-200",
  failed: "bg-red-50 text-red-700 border-red-200",
  pending: "bg-amber-50 text-amber-800 border-amber-200",
  blocked_missing_fields: "bg-red-50 text-red-700 border-red-200",
  confirmed: "bg-green-50 text-green-800 border-green-200",
};

const LABELS: Record<string, string> = {
  uploaded: "extracting…",
  extracted: "ready to verify",
  blocked_missing_fields: "missing required fields",
};

export default function StatusBadge({ status }: { status: string }) {
  return (
    <span
      className={`inline-block rounded-full border px-2 py-0.5 text-xs font-medium ${
        STYLES[status] ?? "bg-slate-50 text-slate-700 border-slate-200"
      }`}
    >
      {LABELS[status] ?? status}
    </span>
  );
}
