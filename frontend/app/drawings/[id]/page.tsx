"use client";

/**
 * Verify one drawing: review the extracted data, correct it by hand or with the
 * assistant, then confirm. Confirming freezes the data and adds it to the
 * knowledge base.
 */

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import StatusBadge from "@/components/StatusBadge";
import BotPanel from "@/components/verify/BotPanel";
import SectionTable from "@/components/verify/SectionTable";
import {
  ApiError,
  confirmVerification,
  getDrawing,
  getExtraction,
  getVerification,
  patchVerification,
  type CheckFlag,
  type Drawing,
  type PatchOperation,
  type Verification,
} from "@/lib/api";
import { SECTIONS, SECTION_LABELS } from "@/lib/fields";

const POLL_MS = 2500;

type Notice = { tone: "error" | "warn" | "ok"; text: string } | null;

export default function VerifyPage() {
  const { id } = useParams<{ id: string }>();
  const [drawing, setDrawing] = useState<Drawing | null>(null);
  const [state, setState] = useState<Verification | null>(null);
  const [flags, setFlags] = useState<CheckFlag[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [highlight, setHighlight] = useState<Set<string>>(new Set());
  const [confirming, setConfirming] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const load = useCallback(async () => {
    try {
      const d = await getDrawing(id);
      setDrawing(d);
      if (d.status === "uploaded") {
        timer.current = setTimeout(load, POLL_MS);
        return;
      }
      if (d.status === "failed") return;
      const [v, extraction] = await Promise.all([getVerification(id), getExtraction(id)]);
      setState(v);
      setFlags(((extraction.checks_json as { flags?: CheckFlag[] }).flags) ?? []);
    } catch (err) {
      const e = err as ApiError;
      setLoadError(e.code === "DRAWING_NOT_FOUND" ? "There is no drawing with this ID." : `${e.message} (${e.code})`);
    }
  }, [id]);

  useEffect(() => {
    load();
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [load]);

  const flagsByItem = useMemo(() => {
    const map = new Map<string, CheckFlag[]>();
    for (const f of flags) if (f.item_id) map.set(f.item_id, [...(map.get(f.item_id) ?? []), f]);
    return map;
  }, [flags]);
  const drawingFlags = flags.filter((f) => !f.item_id);

  /** Handle errors shared by PATCH and confirm. Returns a message for the notice. */
  function explain(err: unknown): string {
    const e = err as ApiError;
    if (e.code === "STALE_REVISION" && e.details.current) {
      setState(e.details.current as Verification);
      return "The draft was changed elsewhere (another tab or person). It has been reloaded; please make your change again.";
    }
    if (e.code === "VERIFICATION_ALREADY_CONFIRMED") {
      load();
      return "This drawing has already been confirmed.";
    }
    const errors = (e.details.errors as { path?: string; problem?: string; msg?: string }[] | undefined) ?? [];
    const detail = errors.slice(0, 3).map((x) => `${x.path ?? ""} ${x.problem ?? x.msg ?? ""}`.trim()).join("; ");
    return `${e.message}${detail ? `: ${detail}` : ""} (${e.code})`;
  }

  async function applyPatch(operations: PatchOperation[], expected?: number): Promise<boolean> {
    if (!state) return false;
    setNotice(null);
    try {
      const next = await patchVerification(id, expected ?? state.revision, operations);
      setState(next);
      setHighlight(new Set());
      return true;
    } catch (err) {
      setNotice({ tone: "error", text: explain(err) });
      return false;
    }
  }

  async function confirm() {
    if (!state) return;
    if (!window.confirm("Confirm this drawing? The data is frozen and added to the knowledge base.")) return;
    setConfirming(true);
    setNotice(null);
    try {
      const next = await confirmVerification(id, state.revision);
      setState(next);
      setDrawing((d) => (d ? { ...d, status: "verified" } : d));
      setNotice({ tone: "ok", text: "Confirmed and added to the knowledge base." });
    } catch (err) {
      const e = err as ApiError;
      if (e.code === "MISSING_REQUIRED_FIELDS") {
        const missing = (e.details.missing_fields as string[] | undefined) ?? [];
        setNotice({ tone: "error", text: `Fill these before confirming: ${missing.join(", ")}.` });
      } else if (e.code === "KNOWLEDGE_BASE_UNAVAILABLE") {
        setNotice({ tone: "error", text: "The knowledge base (Qdrant or the embedding service) is unavailable. Nothing was confirmed; try again later." });
      } else {
        setNotice({ tone: "error", text: explain(err) });
      }
    } finally {
      setConfirming(false);
    }
  }

  // ── states before the draft exists ────────────────────────────────────────
  if (loadError) return <Shell><Box tone="error">{loadError}</Box></Shell>;
  if (!drawing) return <Shell><p className="text-slate-500">Loading…</p></Shell>;
  if (drawing.status === "uploaded")
    return <Shell drawing={drawing}><Box tone="warn">Extraction is still running. This page updates by itself.</Box></Shell>;
  if (drawing.status === "failed")
    return (
      <Shell drawing={drawing}>
        <Box tone="error">
          Extraction failed: {drawing.error_code}. {drawing.error_detail}
          <div className="mt-2"><Link href="/upload" className="underline">Upload again</Link></div>
        </Box>
      </Shell>
    );
  if (!state) return <Shell drawing={drawing}><p className="text-slate-500">Loading the draft…</p></Shell>;

  const confirmed = state.status === "confirmed";
  const draft = state.verified_json;
  const sections = draft as unknown as Record<string, Record<string, unknown>[]>;

  return (
    <Shell drawing={drawing} wide>
      {/* status and confirm */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-white p-4 shadow-sm">
        <div className="space-y-1 text-sm">
          <div className="flex items-center gap-2">
            <StatusBadge status={state.status} />
            <span className="text-slate-500">revision {state.revision}</span>
          </div>
          {confirmed ? (
            <p className="text-green-700">
              Confirmed{state.verified_by ? ` by ${state.verified_by}` : ""}
              {state.verified_at ? ` on ${new Date(state.verified_at).toLocaleString("en-IN")}` : ""}. Read-only.
            </p>
          ) : state.missing_fields.length > 0 ? (
            <p className="text-red-700">Required before confirming: {state.missing_fields.join(", ")}</p>
          ) : (
            <p className="text-slate-500">All required sections are filled.</p>
          )}
        </div>
        {!confirmed && (
          <button
            onClick={confirm}
            disabled={!state.can_confirm || confirming}
            className="rounded-md bg-green-600 px-4 py-2 text-sm font-medium text-white hover:bg-green-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {confirming ? "Confirming…" : "Confirm drawing"}
          </button>
        )}
      </div>

      {notice && <Box tone={notice.tone}>{notice.text}</Box>}

      {state.warnings.length > 0 && (
        <Box tone="warn">
          <p className="font-medium">References to check:</p>
          <ul className="list-disc pl-5">
            {state.warnings.map((w, i) => <li key={i}>{w.message}</li>)}
          </ul>
        </Box>
      )}

      {drawingFlags.length > 0 && !confirmed && (
        <Box tone="warn">
          <p className="font-medium">Extraction checks (from the original extraction, not re-run after edits):</p>
          <ul className="list-disc pl-5">
            {drawingFlags.map((f, i) => <li key={i}>{f.code}: {f.message}</li>)}
          </ul>
        </Box>
      )}

      <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
        <div className="min-w-0 space-y-4">
          <nav className="flex flex-wrap gap-2 text-xs">
            {SECTIONS.map((s) => (
              <a key={s} href={`#section-${s}`} className="rounded-full border bg-white px-2 py-0.5 hover:bg-slate-50">
                {SECTION_LABELS[s]} ({sections[s]?.length ?? 0})
              </a>
            ))}
          </nav>
          {SECTIONS.map((s) => (
            <SectionTable
              key={s}
              section={s}
              items={sections[s] ?? []}
              flags={confirmed ? new Map() : flagsByItem}
              highlight={highlight}
              readOnly={confirmed}
              onPatch={(ops) => applyPatch(ops)}
            />
          ))}
          <P1Check check={draft.p1_check as unknown as Record<string, string>} />
        </div>
        <div className="lg:sticky lg:top-4 lg:self-start">
          <BotPanel
            drawingId={id}
            revision={state.revision}
            draft={draft}
            readOnly={confirmed}
            onAccept={(ops, basedOn) => applyPatch(ops, basedOn)}
            onHighlight={setHighlight}
          />
        </div>
      </div>
    </Shell>
  );
}

function P1Check({ check }: { check: Record<string, string> | undefined }) {
  if (!check) return null;
  return (
    <section className="rounded-xl border bg-white p-4 text-sm shadow-sm">
      <h2 className="mb-2 font-semibold text-slate-900">Extractor&apos;s own check (read-only)</h2>
      <div className="flex flex-wrap gap-2">
        {Object.entries(check).map(([k, v]) => (
          <span
            key={k}
            className={`rounded-full border px-2 py-0.5 text-xs ${
              v === "unreadable" ? "border-red-200 bg-red-50 text-red-700" : "bg-slate-50 text-slate-600"
            }`}
          >
            {k.replace(/_/g, " ")}: {v.replace(/_/g, " ")}
          </span>
        ))}
      </div>
    </section>
  );
}

function Shell({ drawing, wide, children }: { drawing?: Drawing; wide?: boolean; children: React.ReactNode }) {
  return (
    <main className={`mx-auto space-y-4 p-6 ${wide ? "max-w-7xl" : "max-w-2xl"}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <Link href="/upload" className="text-sm text-blue-700 hover:underline">← Upload</Link>
          <h1 className="text-2xl font-bold text-slate-900">{drawing ? drawing.file_name : "Drawing"}</h1>
          {drawing && <p className="font-mono text-xs text-slate-400">{drawing.drawing_id}</p>}
        </div>
        {drawing && <StatusBadge status={drawing.status} />}
      </div>
      {children}
    </main>
  );
}

function Box({ tone, children }: { tone: "error" | "warn" | "ok"; children: React.ReactNode }) {
  const cls = {
    error: "border-red-200 bg-red-50 text-red-700",
    warn: "border-amber-200 bg-amber-50 text-amber-800",
    ok: "border-green-200 bg-green-50 text-green-800",
  }[tone];
  return <div className={`rounded-lg border p-3 text-sm ${cls}`}>{children}</div>;
}
