import type { ServiceState } from "@/lib/api";

interface Props {
  name: string;
  state: ServiceState | "loading" | "fetch-error";
}

const labels: Record<string, string> = {
  postgres: "PostgreSQL",
  mongodb: "MongoDB",
  qdrant: "Qdrant",
  gemini: "Gemini API",
};

const badge: Record<string, { text: string; dot: string; label: string }> = {
  ok: { text: "text-ok", dot: "bg-ok", label: "Connected" },
  error: { text: "text-error", dot: "bg-error", label: "Unreachable" },
  loading: { text: "text-muted", dot: "bg-muted animate-pulse motion-reduce:animate-none", label: "Checking…" },
  "fetch-error": { text: "text-caution", dot: "bg-caution", label: "Backend unreachable" },
};

/** One row of the service list (dark design: a row inside a card, the state in its colour). */
export default function ServiceStatus({ name, state }: Props) {
  const style = badge[state] ?? badge["loading"];
  const displayName = labels[name] ?? name;

  return (
    <div className="flex items-center justify-between border-b border-line px-5 py-3.5 last:border-b-0">
      <span className="text-sm font-semibold text-ink">{displayName}</span>
      <span className={`flex items-center gap-2 text-sm font-medium ${style.text}`}>
        <span className={`inline-block h-2 w-2 rounded-full ${style.dot}`} />
        {style.label}
      </span>
    </div>
  );
}
