/**
 * Home page – live backend health dashboard.
 *
 * This is a Next.js Server Component (the default).
 * It fetches /api/v1/health on every request (cache: "no-store" in lib/api.ts)
 * so the status is always live, not cached.
 *
 * If the backend is unreachable, every service shows "fetch-error"
 * rather than crashing the page.
 * No Figma screen; dark like the rest of the app.
 */

import Link from "next/link";

import ServiceStatus from "@/components/ServiceStatus";
import { ui } from "@/components/ui/design";
import { fetchHealth, type ServiceStatuses } from "@/lib/api";

const SERVICE_KEYS: (keyof ServiceStatuses)[] = [
  "postgres",
  "mongodb",
  "qdrant",
  "gemini",
];

export default async function HomePage() {
  let data: Awaited<ReturnType<typeof fetchHealth>> | null = null;
  let fetchFailed = false;

  try {
    data = await fetchHealth();
  } catch {
    fetchFailed = true;
  }

  const overallOk = !fetchFailed && data?.status === "ok";

  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="max-w-xl space-y-5">
          {/* Header */}
          <div className="space-y-1.5">
            <h1 className={ui.title}>Rocetri — System Status</h1>
            <p className={ui.subtitle}>Module 0 — Infrastructure health</p>
          </div>

          {/* Overall banner */}
          <div
            role="status"
            className={`rounded-xl border-2 p-4 text-center font-semibold ${
              fetchFailed
                ? "border-caution/60 bg-caution/[0.07] text-caution"
                : overallOk
                ? "border-ok/50 bg-ok/[0.06] text-ok"
                : "border-error/60 bg-error/[0.07] text-error"
            }`}
          >
            {fetchFailed
              ? "⚠ Cannot reach backend"
              : overallOk
              ? "✓ All systems operational"
              : "✗ One or more services degraded"}
          </div>

          {/* Per-service rows */}
          <div className={`${ui.card} overflow-hidden`}>
            {SERVICE_KEYS.map((key) => (
              <ServiceStatus
                key={key}
                name={key}
                state={
                  fetchFailed
                    ? "fetch-error"
                    : data
                    ? data.services[key]
                    : "loading"
                }
              />
            ))}
          </div>

          <Link href="/upload" className={`${ui.primary} w-full`}>
            Upload and verify a drawing →
          </Link>

          {/* Footer */}
          <p className="text-xs text-muted">
            Fetched at {new Date().toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" })} IST
          </p>
        </div>
      </main>
    </div>
  );
}
