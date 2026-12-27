"use client";

/**
 * System status (/status): a live backend health page, for testing. Only the development
 * server's side bar links to it.
 *
 * It asks /api/v1/health from the browser: the call needs the user's session cookie, which
 * the Next.js server does not have. Each call costs one Gemini request, so it is made once
 * per visit (not twice under React's development double run).
 *
 * If the backend is unreachable, every service shows "fetch-error"
 * rather than crashing the page.
 * No Figma screen; dark like the rest of the app.
 */

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import ServiceStatus from "@/components/ServiceStatus";
import { ui } from "@/components/ui/design";
import { fetchHealth, type HealthResponse, type ServiceStatuses } from "@/lib/api";

const SERVICE_KEYS: (keyof ServiceStatuses)[] = [
  "postgres",
  "mongodb",
  "qdrant",
  "gemini",
];

export default function SystemStatusPage() {
  // undefined: asking; null: no answer
  const [data, setData] = useState<HealthResponse | null | undefined>(undefined);
  const [fetchedAt, setFetchedAt] = useState("");
  const asked = useRef(false);

  useEffect(() => {
    if (asked.current) return;
    asked.current = true;
    fetchHealth()
      .then(setData)
      .catch(() => setData(null))
      .finally(() => setFetchedAt(new Date().toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" })));
  }, []);

  const checking = data === undefined;
  const fetchFailed = data === null;
  const overallOk = data?.status === "ok";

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
              checking
                ? "border-line bg-surface text-muted"
                : fetchFailed
                ? "border-caution/60 bg-caution/[0.07] text-caution"
                : overallOk
                ? "border-ok/50 bg-ok/[0.06] text-ok"
                : "border-error/60 bg-error/[0.07] text-error"
            }`}
          >
            {checking
              ? "Checking…"
              : fetchFailed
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
                state={fetchFailed ? "fetch-error" : data ? data.services[key] : "loading"}
              />
            ))}
          </div>

          <Link href="/projects" className={`${ui.primary} w-full`}>
            Go to your projects →
          </Link>

          {/* Footer */}
          {fetchedAt && <p className="text-xs text-muted">Fetched at {fetchedAt} IST</p>}
        </div>
      </main>
    </div>
  );
}
