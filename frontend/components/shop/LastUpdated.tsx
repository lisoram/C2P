import { formatIst, type ShopSummary } from "@/lib/api/shop";

/** "Availability last updated 8 Dec, 10:30 pm by Prags" (from /summary). */
export default function LastUpdated({ summary }: { summary: ShopSummary | null }) {
  if (!summary) return null;
  const last = summary.last_availability_update;
  return (
    <p className="text-sm text-muted">
      {last ? (
        <>
          Availability last updated{" "}
          <span className="font-medium text-ink">{formatIst(last.at)}</span> by{" "}
          <span className="font-medium text-ink">{last.by}</span>
        </>
      ) : (
        "Nothing owned yet, so there's no availability to show."
      )}
    </p>
  );
}
