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

import AssistantPanel, { ASSISTANT_ROOM } from "@/components/assistant/AssistantPanel";
import { DrawingSlot, useDrawingWindow } from "@/components/drawing/DrawingWindow";
import StatusBadge from "@/components/StatusBadge";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import NextStep from "@/components/ui/NextStep";
import { ErrorIcon, WarningIcon } from "@/components/ui/icons";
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
import { askVerificationAssistant } from "@/lib/api/assistant";
import { SECTIONS, SECTION_LABELS } from "@/lib/fields";
import { scrollBehavior } from "@/lib/motion";
import { stepsChanged } from "@/components/shell/stepRules";
import { BUTTON_ROOM } from "@/components/assistant/AssistantButton";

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
  // the user's own confirm (or discard) has just made the drawing confirmed: NextStep tells them
  const [justDone, setJustDone] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [showDrawing, setShowDrawing] = useState(false);
  const [assistantOpen, setAssistantOpen] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const markRows = useCallback((keys: string[]) => setHighlight(new Set(keys)), []);

  // Popped out (DrawingWindow), the drawing counts as closed here: no column, and "Bring drawing
  // back" in the title row, also while the page is still loading.
  const drawingWindow = useDrawingWindow(id, () => closeDrawing());
  const out = drawingWindow.out;
  const docked = showDrawing && !out;
  const wasOut = useRef(false);
  useEffect(() => {
    // still chosen while out, so putting it back (here or on Part model) shows it in its column
    if (out) setShowDrawing(true);
    // put back below xl, where the assistant covers the page: like "Show drawing", fold the
    // assistant away (its chat is kept); wider, the drawing and the assistant share the room
    else if (wasOut.current && showDrawing && window.innerWidth < 1152) setAssistantOpen(false);
    wasOut.current = out;
  }, [out, showDrawing]);

  function closeDrawing() {
    drawingWindow.close();
    setShowDrawing(false);
    toggle.current?.focus();
  }

  // in the place of "Show / Hide drawing" (the same button, so the focus stays on it)
  const bringBack = out ? (
    <button ref={toggle} onClick={drawingWindow.putBack} className={ui.secondary}>
      Bring drawing back
    </button>
  ) : undefined;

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
    setJustDone(false);
    try {
      const next = await run();
      stepsChanged(); // confirm, reopen or discard: the later steps open or lock
      setState(next);
      setJustDone(next.status === "confirmed");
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
    setJustDone(false);
    try {
      setViewing(await getVersion(id, version));
      window.scrollTo({ top: 0, behavior: scrollBehavior() });
    } catch (err) {
      setNotice({ tone: "error", text: explain(err) });
    }
  }

  // ── states before the draft exists ────────────────────────────────────────
  if (loadError) return <Shell actions={bringBack}><Box tone="error">{loadError}</Box></Shell>;
  if (!drawing) return <Shell actions={bringBack}><p className="text-muted">Loading…</p></Shell>;
  if (drawing.status === "uploaded")
    return <Shell drawing={drawing} actions={bringBack}><Box tone="warn">Extraction is still running. This page updates by itself.</Box></Shell>;
  if (drawing.status === "failed")
    return (
      <Shell drawing={drawing} actions={bringBack}>
        <Box tone="error">
          Extraction failed: {drawing.error_code}. {drawing.error_detail}
          <div className="mt-2"><Link href={`/upload?project=${drawing.project_id}`} className="underline">Upload again</Link></div>
        </Box>
      </Shell>
    );
  if (!state) return <Shell drawing={drawing} actions={bringBack}><p className="text-muted">Loading the draft…</p></Shell>;

  const confirmed = state.status === "confirmed";
  const editingVerified = !confirmed && !!state.confirmed_version;
  const readOnly = confirmed || viewing !== null;
  const shown: ExtractionResult = (viewing?.verified_json ?? state.verified_json) as ExtractionResult;
  const sections = shown as unknown as Record<string, Record<string, unknown>[]>;
  const blocking = checks.filter((c) => c.blocking);
  const drawingLevel = checks.filter((c) => !c.item_id);
  const nextVersion = (state.confirmed_version ?? 0) + 1;

  // with both the drawing and the assistant open, the drawing takes the tables' place
  // (only a very wide screen has room for all three)
  const both = docked && assistantOpen;
  const sideVersions = !docked && !assistantOpen && versions.length > 0;

  const actions = (
    <>
      {bringBack ?? (
        <button
          ref={toggle}
          onClick={() => {
            if (showDrawing) return closeDrawing();
            setShowDrawing(true);
            // below xl the assistant covers the page: fold it away to show the drawing
            if (window.innerWidth < 1152) setAssistantOpen(false);
          }}
          aria-expanded={showDrawing}
          className={ui.secondary}
        >
          {showDrawing ? "Hide drawing" : "Show drawing"}
        </button>
      )}
      {confirmed && (
        <button
          onClick={() => act(() => reopenVerification(id, state.revision), "You can edit the verified data now.")}
          disabled={busy}
          className={ui.secondary}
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
          className={`${ui.secondary} text-error`}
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
          className={ui.primary}
        >
          {busy ? "Working…" : editingVerified ? `Confirm as version ${nextVersion}` : "Confirm drawing"}
        </button>
      )}
      {/* the next step, once confirmed; not while an earlier version is on screen */}
      <NextStep step="part-model" drawingId={id} shown={confirmed && !viewing} announce={justDone} />
    </>
  );

  return (
    <div className={assistantOpen ? `bg-canvas ${ASSISTANT_ROOM}` : undefined}>
    <Shell drawing={drawing} wide actions={actions}>
      <div
        className={`grid gap-5 ${
          both
            ? "min-[1710px]:grid-cols-[minmax(0,1fr)_32.5rem] min-[1710px]:grid-rows-[auto_1fr]"
            : docked
              ? "xl:grid-cols-[minmax(0,1fr)_32.5rem] xl:grid-rows-[auto_1fr]"
              : sideVersions
                ? "lg:grid-cols-[1fr_20rem]"
                : ""
        }`}
      >
        <div
          className={`min-w-0 space-y-5 ${
            both ? "min-[1710px]:col-start-1" : docked ? "xl:col-start-1" : sideVersions ? "lg:col-span-2" : ""
          }`}
        >
          {/* status */}
          <div className={`${ui.card} px-4 py-3 text-[13px]`}>
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={state.status} dark />
                {state.confirmed_version && (
                  <span className="rounded-full border border-ok/30 bg-ok/[0.06] px-2 py-0.5 text-xs text-ok">
                    verified version {state.confirmed_version}
                  </span>
                )}
                <span className="text-muted">revision {state.revision}</span>
              </div>
              {confirmed && (
                <p className="text-ok">
                  Confirmed{state.verified_at ? ` on ${when(state.verified_at)}` : ""}. Read-only.
                </p>
              )}
              {editingVerified && (
                <p className="text-caution">
                  Editing verified data. Version {state.confirmed_version} stays the valid one until you confirm these
                  changes as version {nextVersion}, or discard them.
                </p>
              )}
              {!confirmed && (state.missing_fields.length > 0 || blocking.length > 0) && (
                <p className="text-error">
                  {blocking.length + state.missing_fields.length} problem(s) to fix before confirming (listed below).
                </p>
              )}
              {!confirmed && state.can_confirm && <p className="text-muted">Nothing blocks confirming.</p>}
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
            <Box tone="error" label="Must fix">
              <p className="font-medium">Before confirming (P1 data missing):</p>
              <ul className="list-disc pl-5">
                {state.missing_fields.map((f) => <li key={f}>Section “{f}” is empty.</li>)}
                {blocking.map((c, i) => (
                  <li key={i}>
                    {c.item_id && <span className="font-mono text-xs">{c.item_id}: </span>}
                    {c.message}
                  </li>
                ))}
              </ul>
              <p className="mt-1 text-xs">Fix them in the tables (or ask the assistant, bottom right); each fix is re-checked at once.</p>
            </Box>
          )}

          {!viewing && drawingLevel.some((c) => !c.blocking) && (
            <Box tone="warn" label="Worth checking">
              <p className="font-medium">Does not block confirming:</p>
              <ul className="list-disc pl-5">
                {drawingLevel.filter((c) => !c.blocking).map((c, i) => <li key={i}>{c.message}</li>)}
              </ul>
            </Box>
          )}

          {!viewing && state.warnings.length > 0 && (
            <Box tone="warn" label="Warning">
              <p className="font-medium">References to check:</p>
              <ul className="list-disc pl-5">
                {state.warnings.map((w, i) => <li key={i}>{w.message}</li>)}
              </ul>
            </Box>
          )}

          <nav className={`flex flex-wrap gap-2 ${both ? "xl:hidden min-[1710px]:flex" : ""}`} aria-label="Sections">
            {SECTIONS.map((s) => {
              const flags = viewing
                ? []
                : (sections[s] ?? []).flatMap((it) => checksByItem.get(String((it as { id?: unknown }).id ?? "")) ?? []);
              const blocks = flags.some((f) => f.blocking);
              return (
                <a
                  key={s}
                  href={`#section-${s}`}
                  title={flags.length ? `${flags.length} item(s) to check${blocks ? ", some block confirming" : ""}` : undefined}
                  className={`${ui.chip} inline-flex items-center gap-1.5 font-medium ${
                    blocks ? "border-error/60 text-ink hover:border-accent" : flags.length ? "border-caution/50 text-ink hover:border-accent" : ui.chipOff
                  }`}
                >
                  {blocks ? <ErrorIcon className="text-error" /> : flags.length > 0 && <WarningIcon className="text-caution" />}
                  {SECTION_LABELS[s]} {sections[s]?.length ?? 0}
                  {flags.length > 0 && <span className="sr-only"> ({blocks ? "has problems that block confirming" : "has items to check"})</span>}
                </a>
              );
            })}
          </nav>
        </div>
        <div
          className={`min-w-0 space-y-[14px] ${
            both
              ? "xl:hidden min-[1710px]:col-start-1 min-[1710px]:block pin-actions"
              : docked
                ? "pin-actions xl:col-start-1"
                : sideVersions
                  ? "lg:col-start-1"
                  : ""
          }`}
        >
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
        {docked && (
          <div
            className={`order-first flex max-h-[calc(var(--full-h)*0.7)] min-h-0 flex-col ${
              both
                ? "xl:max-h-[calc(var(--full-h)-var(--app-header-h)-2rem)] min-[1710px]:order-none min-[1710px]:sticky min-[1710px]:top-[calc(var(--app-header-h)+1rem)] min-[1710px]:col-start-2 min-[1710px]:row-span-2 min-[1710px]:row-start-1 min-[1710px]:self-start"
                : "xl:order-none xl:sticky xl:top-[calc(var(--app-header-h)+1rem)] xl:col-start-2 xl:row-span-2 xl:row-start-1 xl:max-h-[calc(var(--full-h)-var(--app-header-h)-2rem)] xl:self-start"
            }`}
          >
            <DrawingSlot drawingId={id} />
          </div>
        )}
        {versions.length > 0 && (
          <section
            className={`${ui.card} overflow-hidden text-sm ${
              sideVersions
                ? "lg:sticky lg:top-[calc(var(--app-header-h)+1rem)] lg:col-start-2 lg:row-start-2 lg:self-start"
                : docked
                  ? "xl:col-start-1"
                  : ""
            }`}
          >
            <div className={ui.cardHead}>
              <h2 className={ui.cardTitle}>Verified versions</h2>
            </div>
            <ul className="divide-y px-4">
              {versions.map((v) => (
                <li key={v.version} className="flex items-center justify-between py-1.5">
                  <span>
                    <span className="font-medium">v{v.version}</span>
                    {v.version === state.confirmed_version && <span className="ml-1 text-xs text-ok">(current)</span>}
                    <span className="ml-2 text-xs text-muted">{when(v.verified_at)}</span>
                  </span>
                  {viewing?.version === v.version ? (
                    <button onClick={() => setViewing(null)} className="text-xs text-muted hover:underline">Close</button>
                  ) : (
                    <button onClick={() => view(v.version)} className={`text-xs ${ui.link}`}>View</button>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </Shell>
    <AssistantPanel
      title="Assistant"
      about={viewing ? "Answers are about the current data, not the version you are viewing." : "About this drawing's data."}
      open={assistantOpen}
      onOpen={() => setAssistantOpen(true)}
      onClose={() => setAssistantOpen(false)}
      revision={state.revision}
      send={(message, history) => askVerificationAssistant(id, message, state.revision, history)}
      onAccept={async (proposal) => {
        setViewing(null);
        return applyPatch(proposal.operations, proposal.based_on_revision);
      }}
      onHighlight={markRows}
    />
    </div>
  );
}

function P1Check({ check }: { check: Record<string, string> | undefined }) {
  if (!check) return null;
  return (
    <section className={`${ui.card} overflow-hidden text-sm`}>
      <div className={ui.cardHead}>
        <h2 className={ui.cardTitle}>Extractor&apos;s own check (read-only)</h2>
      </div>
      <div className="flex flex-wrap gap-2 p-4">
        {Object.entries(check).map(([k, v]) => (
          <span
            key={k}
            className={`rounded-full border px-2 py-0.5 text-xs ${
              v === "unreadable" ? "border-error/50 bg-error/[0.07] text-error" : "bg-canvas text-ink/80"
            }`}
          >
            {k.replace(/_/g, " ")}: {v.replace(/_/g, " ")}
          </span>
        ))}
      </div>
    </section>
  );
}

function Shell({
  drawing,
  wide,
  actions,
  children,
}: {
  drawing?: Drawing;
  wide?: boolean;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className={ui.page}>
      <main className={`${ui.content} ${BUTTON_ROOM} ${wide ? "" : "!max-w-3xl"}`}>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-4">
          <div className="min-w-0 flex-1 basis-80 space-y-1.5">
            <Link href={drawing ? `/verified?project=${drawing.project_id}` : "/verified"} className="text-[13px] text-muted transition-colors duration-200 ease-out hover:text-ink">
              ← Verified drawings
            </Link>
            <h1 className={ui.title}>Verify drawing</h1>
            <p className={ui.subtitle}>Check what was read from the drawing, fix mistakes, then confirm.</p>
            {drawing && (
              <p className="flex flex-wrap items-center gap-2 text-xs text-muted">
                <span className="font-medium text-ink">{drawing.file_name}</span>
                <span className="font-mono">{drawing.drawing_id}</span>
                <StatusBadge status={drawing.status} dark />
              </p>
            )}
          </div>
          {actions && <div className="ml-auto flex max-w-full flex-wrap items-center justify-end gap-3">{actions}</div>}
        </div>
        {children}
      </main>
    </div>
  );
}

function Box({ tone, label, children }: { tone: "error" | "warn" | "ok"; label?: string; children: React.ReactNode }) {
  return (
    <Callout tone={tone} label={tone === "ok" ? "" : label}>
      {children}
    </Callout>
  );
}
