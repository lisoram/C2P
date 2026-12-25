"use client";

/**
 * Verify one drawing: review the extracted data, correct it by hand or with the
 * assistant, then confirm. Confirming needs every P1 problem fixed; it stores a
 * numbered version and adds the data to the knowledge base.
 *
 * A confirmed drawing can be edited again ("Edit verified data"): the last
 * confirmed version stays valid until the edits are confirmed as the next
 * version, or discarded. Earlier versions can be viewed read-only.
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
  discardEdits,
  getDrawing,
  getVerification,
  getVersion,
  listVersions,
  patchVerification,
  reopenVerification,
  type Drawing,
  type ExtractionResult,
  type PatchOperation,
  type ReviewCheck,
  type Verification,
  type Version,
  type VersionSummary,
} from "@/lib/api";
import { SECTIONS, SECTION_LABELS } from "@/lib/fields";

const POLL_MS = 2500;

type Notice = { tone: "error" | "warn" | "ok"; text: string } | null;

const when = (iso?: string | null) => (iso ? new Date(iso).toLocaleString("en-IN") : "");

export default function VerifyPage() {
  const { id } = useParams<{ id: string }>();
  const [drawing, setDrawing] = useState<Drawing | null>(null);
  const [state, setState] = useState<Verification | null>(null);
  const [versions, setVersions] = useState<VersionSummary[]>([]);
  const [viewing, setViewing] = useState<Version | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [highlight, setHighlight] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refreshVersions = useCallback(async (v: Verification) => {
    setVersions(v.confirmed_version ? await listVersions(id).catch(() => []) : []);
  }, [id]);

  const load = useCallback(async () => {
    try {
      const d = await getDrawing(id);
      setDrawing(d);
      if (d.status === "uploaded") {
        timer.current = setTimeout(load, POLL_MS);
        return;
      }
      if (d.status === "failed") return;
      const v = await getVerification(id);
      setState(v);
      await refreshVersions(v);
    } catch (err) {
      const e = err as ApiError;
      setLoadError(e.code === "DRAWING_NOT_FOUND" ? "There is no drawing with this ID." : `${e.message} (${e.code})`);
    }
  }, [id, refreshVersions]);

  useEffect(() => {
    load();
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [load]);

  const checks: ReviewCheck[] = useMemo(() => state?.checks ?? [], [state]);
  const checksByItem = useMemo(() => {
    const map = new Map<string, ReviewCheck[]>();
    for (const c of checks) if (c.item_id) map.set(c.item_id, [...(map.get(c.item_id) ?? []), c]);
    return map;
  }, [checks]);

  /** Handle errors shared by every write. Returns a message for the notice. */
  function explain(err: unknown): string {
    const e = err as ApiError;
    if (e.code === "STALE_REVISION" && e.details.current) {
      setState(e.details.current as Verification);
      return "The draft was changed elsewhere (another tab or person). It has been reloaded; please make your change again.";
    }
    if (e.code === "VERIFICATION_ALREADY_CONFIRMED") {
      load();
      return "This drawing is confirmed. Use “Edit verified data” to change it.";
    }
    if (e.code === "P1_DATA_MISSING") {
      const list = (e.details.checks as ReviewCheck[] | undefined) ?? [];
      return `Fix these first: ${list.map((c) => c.message).join(" · ")}`;
    }
    if (e.code === "MISSING_REQUIRED_FIELDS") {
      const missing = (e.details.missing_fields as string[] | undefined) ?? [];
      return `Fill these before confirming: ${missing.join(", ")}.`;
    }
    if (e.code === "KNOWLEDGE_BASE_UNAVAILABLE")
      return "The knowledge base (Qdrant or the embedding service) is unavailable. Nothing was confirmed; try again later.";
    const errors = (e.details.errors as { path?: string; problem?: string; msg?: string }[] | undefined) ?? [];
    const detail = errors.slice(0, 3).map((x) => `${x.path ?? ""} ${x.problem ?? x.msg ?? ""}`.trim()).join("; ");
    return `${e.message}${detail ? `: ${detail}` : ""} (${e.code})`;
  }

  async function applyPatch(operations: PatchOperation[], expected?: number): Promise<boolean> {
    if (!state) return false;
    setNotice(null);
    try {
      setState(await patchVerification(id, expected ?? state.revision, operations));
      setHighlight(new Set());
      return true;
    } catch (err) {
      setNotice({ tone: "error", text: explain(err) });
      return false;
    }
  }

  async function act(run: () => Promise<Verification>, ok?: string, question?: string) {
    if (question && !window.confirm(question)) return;
    setBusy(true);
    setNotice(null);
    try {
      const next = await run();
      setState(next);
      setViewing(null);
      setHighlight(new Set());
      if (next.status === "confirmed") setDrawing((d) => (d ? { ...d, status: "verified" } : d));
      await refreshVersions(next);
      if (ok) setNotice({ tone: "ok", text: ok });
    } catch (err) {
      setNotice({ tone: "error", text: explain(err) });
    } finally {
      setBusy(false);
    }
  }

  async function view(version: number) {
    try {
      setViewing(await getVersion(id, version));
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setNotice({ tone: "error", text: explain(err) });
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
  const editingVerified = !confirmed && !!state.confirmed_version;
  const readOnly = confirmed || viewing !== null;
  const shown: ExtractionResult = (viewing?.verified_json ?? state.verified_json) as ExtractionResult;
  const sections = shown as unknown as Record<string, Record<string, unknown>[]>;
  const blocking = checks.filter((c) => c.blocking);
  const drawingLevel = checks.filter((c) => !c.item_id);
  const nextVersion = (state.confirmed_version ?? 0) + 1;

  return (
    <Shell drawing={drawing} wide>
      {/* status and actions */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-white p-4 shadow-sm">
        <div className="space-y-1 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={state.status} />
            {state.confirmed_version && (
              <span className="rounded-full border border-green-200 bg-green-50 px-2 py-0.5 text-xs text-green-800">
                verified version {state.confirmed_version}
              </span>
            )}
            <span className="text-slate-400">revision {state.revision}</span>
          </div>
          {confirmed && (
            <p className="text-green-700">
              Confirmed{state.verified_at ? ` on ${when(state.verified_at)}` : ""}. Read-only.
            </p>
          )}
          {editingVerified && (
            <p className="text-amber-800">
              Editing verified data. Version {state.confirmed_version} stays the valid one until you confirm these
              changes as version {nextVersion}, or discard them.
            </p>
          )}
          {!confirmed && (state.missing_fields.length > 0 || blocking.length > 0) && (
            <p className="text-red-700">
              {blocking.length + state.missing_fields.length} problem(s) to fix before confirming (listed below).
            </p>
          )}
          {!confirmed && state.can_confirm && <p className="text-slate-500">Nothing blocks confirming.</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          {confirmed && (
            <button
              onClick={() => act(() => reopenVerification(id, state.revision), "You can edit the verified data now.")}
              disabled={busy}
              className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium hover:bg-slate-50 disabled:opacity-50"
            >
              ✎ Edit verified data
            </button>
          )}
          {editingVerified && (
            <button
              onClick={() => act(() => discardEdits(id, state.revision),
                `Changes discarded; back to version ${state.confirmed_version}.`,
                `Discard all changes since version ${state.confirmed_version}?`)}
              disabled={busy}
              className="rounded-md border border-red-200 bg-white px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-50"
            >
              Discard changes
            </button>
          )}
          {!confirmed && (
            <button
              onClick={() => act(() => confirmVerification(id, state.revision),
                `Confirmed as version ${nextVersion} and added to the knowledge base.`,
                editingVerified
                  ? `Confirm these changes as version ${nextVersion}? It replaces version ${state.confirmed_version} in the knowledge base.`
                  : "Confirm this drawing? It is stored as version 1 and added to the knowledge base.")}
              disabled={!state.can_confirm || busy}
              title={state.can_confirm ? undefined : "Fix the problems listed below first"}
              className="rounded-md bg-green-600 px-4 py-2 text-sm font-medium text-white hover:bg-green-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy ? "Working…" : editingVerified ? `Confirm as version ${nextVersion}` : "Confirm drawing"}
            </button>
          )}
        </div>
      </div>

      {notice && <Box tone={notice.tone}>{notice.text}</Box>}

      {viewing && (
        <Box tone="warn">
          Viewing version {viewing.version} (confirmed {when(viewing.verified_at)}), read-only.{" "}
          <button onClick={() => setViewing(null)} className="font-medium underline">Back to the current data</button>
        </Box>
      )}

      {!viewing && !confirmed && (state.missing_fields.length > 0 || blocking.length > 0) && (
        <Box tone="error">
          <p className="font-medium">Must be fixed before confirming (P1 data missing):</p>
          <ul className="list-disc pl-5">
            {state.missing_fields.map((f) => <li key={f}>Section “{f}” is empty.</li>)}
            {blocking.map((c, i) => (
              <li key={i}>
                {c.item_id && <span className="font-mono text-xs">{c.item_id}: </span>}
                {c.message}
              </li>
            ))}
          </ul>
          <p className="mt-1 text-xs">Fix them in the tables (or ask the assistant); each fix is re-checked at once.</p>
        </Box>
      )}

      {!viewing && drawingLevel.some((c) => !c.blocking) && (
        <Box tone="warn">
          <p className="font-medium">Worth checking (does not block confirming):</p>
          <ul className="list-disc pl-5">
            {drawingLevel.filter((c) => !c.blocking).map((c, i) => <li key={i}>{c.message}</li>)}
          </ul>
        </Box>
      )}

      {!viewing && state.warnings.length > 0 && (
        <Box tone="warn">
          <p className="font-medium">References to check:</p>
          <ul className="list-disc pl-5">
            {state.warnings.map((w, i) => <li key={i}>{w.message}</li>)}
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
              flags={viewing ? new Map() : checksByItem}
              highlight={highlight}
              readOnly={readOnly}
              onPatch={(ops) => applyPatch(ops)}
            />
          ))}
          <P1Check check={shown.p1_check as unknown as Record<string, string>} />
        </div>
        <div className="space-y-4 lg:sticky lg:top-[calc(var(--app-header-h)+1rem)] lg:self-start">
          {!readOnly && (
            <BotPanel
              drawingId={id}
              revision={state.revision}
              draft={state.verified_json}
              readOnly={readOnly}
              onAccept={(ops, basedOn) => applyPatch(ops, basedOn)}
              onHighlight={setHighlight}
            />
          )}
          {versions.length > 0 && (
            <section className="rounded-xl border bg-white p-4 text-sm shadow-sm">
              <h2 className="mb-2 font-semibold text-slate-900">Verified versions</h2>
              <ul className="divide-y">
                {versions.map((v) => (
                  <li key={v.version} className="flex items-center justify-between py-1.5">
                    <span>
                      <span className="font-medium">v{v.version}</span>
                      {v.version === state.confirmed_version && <span className="ml-1 text-xs text-green-700">(current)</span>}
                      <span className="ml-2 text-xs text-slate-400">{when(v.verified_at)}</span>
                    </span>
                    {viewing?.version === v.version ? (
                      <button onClick={() => setViewing(null)} className="text-xs text-slate-500 hover:underline">Close</button>
                    ) : (
                      <button onClick={() => view(v.version)} className="text-xs text-blue-700 hover:underline">View</button>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}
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
          <Link href="/verified" className="text-sm text-blue-700 hover:underline">← Verified drawings</Link>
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
