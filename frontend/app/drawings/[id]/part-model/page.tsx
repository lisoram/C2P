"use client";

/**
 * Module 2.5 review screen (interim UI, same approach as Module 2's verify page): generate
 * the part model of a verified drawing, review and fix it, then confirm it for Module 4.
 *
 * States: no part model yet (Generate) · generating (up to 180 s, everything disabled) ·
 * generation failed (error, the previous version stays on screen) · draft / blocked (editable;
 * gate issues shown next to their feature or field, also after a 409 on confirm) ·
 * confirmed (read-only, "Generate new version").
 *
 * The backend owns every rule: this page sends JSON-patch operations with the revision it
 * last saw and shows what comes back.
 */

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import AssistantPanel, { ASSISTANT_ROOM } from "@/components/assistant/AssistantPanel";
import { DrawingSlot, useDrawingWindow } from "@/components/drawing/DrawingWindow";
import FeatureTable from "@/components/part-model/FeatureTable";
import type { Facts } from "@/components/part-model/facts";
import {
  AddFeatureForm,
  draftFrom,
  GenerationNotes,
  RejectedFeatures,
  UnassignedFacts,
  type Draft,
} from "@/components/part-model/GenerationReport";
import { BoundingBoxPanel, MaterialPanel } from "@/components/part-model/PartPanel";
import StockPanel from "@/components/part-model/StockPanel";
import { Box, describeError, Panel, when, type Tone } from "@/components/part-model/ui";
import StatusBadge from "@/components/StatusBadge";
import { ui } from "@/components/ui/design";
import { ErrorIcon } from "@/components/ui/icons";
import NextStep from "@/components/ui/NextStep";
import { getDrawing, getVersion, type Drawing, type PatchOperation } from "@/lib/api";
import { askPartModelAssistant, type PartAssistantProposal, type PartAssistantReply } from "@/lib/api/assistant";
import { scrollBehavior } from "@/lib/motion";
import { stepsChanged } from "@/components/shell/stepRules";
import { BUTTON_ROOM } from "@/components/assistant/AssistantButton";
import {
  ApiError,
  confirmPartModel,
  generatePartModel,
  GENERATION_LIMIT_S,
  getPartModel,
  getVocabulary,
  patchPartModel,
  suggestStock,
  type GateIssue,
  type PartModel,
  type StockSuggestion,
  type Vocabulary,
} from "@/lib/api/partModel";

const POLL_MS = 5000;
const FIELD_CODES = {
  material: ["MATERIAL_MISSING"],
  box: ["BOUNDING_BOX_MISSING", "TURNING_AXIS_UNCLEAR"],
  features: ["NO_FEATURES"],
  stock: ["STOCK_MISSING", "STOCK_MATERIAL_MISMATCH", "STOCK_SHAPE_MISMATCH", "STOCK_TOO_SMALL"],
  facts: ["UNASSIGNED_FACT"],
} as const;

type Notice = { tone: Tone; text: React.ReactNode } | null;

export default function PartModelPage() {
  const { id } = useParams<{ id: string }>();
  const [drawing, setDrawing] = useState<Drawing | null>(null);
  const [vocab, setVocab] = useState<Vocabulary | null>(null);
  const [model, setModel] = useState<PartModel | null>(null);
  const [none, setNone] = useState(false); // GET 404: nothing generated yet
  const [showDrawing, setShowDrawing] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [highlight, setHighlight] = useState<Set<string>>(new Set());
  const markRows = useCallback((keys: string[]) => setHighlight(new Set(keys)), []);

  // Popped out (DrawingWindow), the drawing counts as closed here: no column, and "Bring drawing
  // back" in the title row, also while loading or before there is a part model.
  const drawingWindow = useDrawingWindow(id, () => closeDrawing());
  const out = drawingWindow.out;
  const docked = showDrawing && !out;
  const wasOut = useRef(false);
  useEffect(() => {
    // still chosen while out, so putting it back (here or on Verify) shows it in its column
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
  const [facts, setFacts] = useState<Facts | null>(null);
  const [suggestion, setSuggestion] = useState<StockSuggestion | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [generatingSince, setGeneratingSince] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [waiting, setWaiting] = useState(false); // another request is generating
  const [busy, setBusy] = useState(false);
  // the user's own confirm has just finished this step: NextStep tells them
  const [justDone, setJustDone] = useState(false);
  const [adding, setAdding] = useState<Draft | null>(null);
  const poll = useRef<ReturnType<typeof setTimeout> | null>(null);

  // ── loading ─────────────────────────────────────────────────────────────
  const loadModel = useCallback(async (): Promise<PartModel | null> => {
    try {
      const m = await getPartModel(id);
      setModel(m);
      setNone(false);
      return m;
    } catch (err) {
      const e = err as ApiError;
      if (e.code === "PART_MODEL_NOT_FOUND") {
        setNone(true);
        return null;
      }
      throw e;
    }
  }, [id]);

  useEffect(() => {
    (async () => {
      try {
        const [d, v] = await Promise.all([getDrawing(id), getVocabulary()]);
        setDrawing(d);
        setVocab(v);
        await loadModel();
      } catch (err) {
        const e = err as ApiError;
        setLoadError(e.code === "DRAWING_NOT_FOUND" ? "There is no drawing with this ID." : describeError(e));
      }
    })();
    return () => {
      if (poll.current) clearTimeout(poll.current);
    };
  }, [id, loadModel]);

  // the verified facts of the snapshot the model was built from (for refs and unassigned facts)
  const snapshotVersion = model?.verification_version ?? null;
  useEffect(() => {
    if (snapshotVersion === null) return;
    getVersion(id, snapshotVersion)
      .then((v) => setFacts(v.verified_json as unknown as Facts))
      .catch(() => setFacts(null));
  }, [id, snapshotVersion]);

  // generation timer
  useEffect(() => {
    if (generatingSince === null) return;
    const t = setInterval(() => setElapsed(Math.round((Date.now() - generatingSince) / 1000)), 1000);
    return () => clearInterval(t);
  }, [generatingSince]);

  /** Another request (tab, person) is generating: reload until a newer version appears. */
  function waitForOther(previousVersion: number, started = Date.now()) {
    setWaiting(true);
    poll.current = setTimeout(async () => {
      const m = await loadModel().catch(() => null);
      if (m && m.version > previousVersion) {
        setWaiting(false);
        setSuggestion(null);
        setNotice({ tone: "ok", text: `Version ${m.version} was generated by the other request and is shown now.` });
      } else if (Date.now() - started > (GENERATION_LIMIT_S + 30) * 1000) {
        setWaiting(false);
        setNotice({ tone: "warn", text: "The other generation did not produce a new version (it may have failed). You can generate again." });
      } else waitForOther(previousVersion, started);
    }, POLL_MS);
  }

  // ── actions ─────────────────────────────────────────────────────────────
  async function generate() {
    if (model && !window.confirm(
      model.status === "confirmed"
        ? `Generate a new version? Confirmed version ${model.version} is kept; the new version starts as a draft.`
        : `Generate a new version? Version ${model.version} and your edits to it are kept, but the new version starts again from the drawing.`,
    )) return;
    const previous = model?.version ?? 0;
    setJustDone(false);
    setNotice(null);
    setElapsed(0);
    setGeneratingSince(Date.now());
    const t0 = Date.now();
    try {
      const g = await generatePartModel(id);
      stepsChanged();
      setModel(g);
      setNone(false);
      setSuggestion(g.stock_suggestion ?? null);
      setNotice({ tone: "ok", text: `Version ${g.version} generated in ${Math.round((Date.now() - t0) / 1000)} s. Review it below.` });
    } catch (err) {
      const e = err as ApiError;
      const kept = model ? ` Version ${model.version} is unchanged and still shown.` : "";
      if (e.code === "AI_UNAVAILABLE")
        setNotice({ tone: "error", text: `Generation failed: the AI service is unavailable or answered badly, so nothing was stored.${kept} Try again in a minute.` });
      else if (e.code === "GENERATION_IN_PROGRESS") {
        setNotice({ tone: "warn", text: "A generation for this drawing is already running (another tab or person). This page reloads when it finishes." });
        waitForOther(previous);
      } else if (e.code === "VERIFICATION_NOT_CONFIRMED")
        setNotice({
          tone: "error",
          text: (
            <>
              The drawing&apos;s verification is not confirmed (it may be reopened for editing). Confirm it first:{" "}
              <Link href={`/drawings/${id}`} className="underline">open the verification</Link>.
            </>
          ),
        });
      else if (e.status === 502 || e.status === 504 || e.code === "NETWORK_ERROR") {
        setNotice({ tone: "warn", text: `The request was cut off (${e.code}) but the generation may still finish on the server. Waiting for it…` });
        waitForOther(previous);
      } else setNotice({ tone: "error", text: `Generation failed: ${describeError(e)}.${kept}` });
    } finally {
      setGeneratingSince(null);
    }
  }

  /** Handles the errors every write can get; returns the notice text. */
  function explain(err: unknown): string {
    const e = err as ApiError;
    if (e.code === "STALE_REVISION" && e.details.current) {
      setModel(e.details.current as PartModel);
      return "The part model was changed elsewhere (another tab or person). It has been reloaded; please make your change again.";
    }
    if (e.code === "PART_MODEL_CONFIRMED") {
      loadModel();
      return "This version is confirmed and can no longer be changed. Generate a new version to change it.";
    }
    return describeError(e);
  }

  async function applyPatch(ops: PatchOperation[], ok?: string, version?: number): Promise<boolean> {
    if (!model) return false;
    setNotice(null);
    try {
      setModel(await patchPartModel(id, model.revision, ops, version));
      if (ok) setNotice({ tone: "ok", text: ok });
      return true;
    } catch (err) {
      setNotice({ tone: "error", text: explain(err) });
      return false;
    }
  }

  async function suggest(allowance?: number, version?: number): Promise<boolean> {
    if (!model) return false;
    setNotice(null);
    try {
      const r = await suggestStock(id, model.revision, allowance, version);
      setModel(r);
      setSuggestion(r.stock_suggestion);
      return r.stock_suggestion.status === "suggested";
    } catch (err) {
      setNotice({ tone: "error", text: explain(err) });
      return false;
    }
  }

  /** The assistant's proposal, saved through the same calls as a change made by hand. */
  function accept(p: PartAssistantProposal): Promise<boolean> {
    if (p.suggested_stock_allowance != null) return suggest(p.suggested_stock_allowance, p.version);
    return applyPatch(p.operations, "Saved.", p.version);
  }

  async function confirm() {
    if (!model) return;
    if (!window.confirm(`Confirm part model version ${model.version}? It becomes read-only and is what process planning uses.`)) return;
    setBusy(true);
    setNotice(null);
    setJustDone(false);
    try {
      const m = await confirmPartModel(id, model.revision);
      stepsChanged();
      setModel(m);
      setJustDone(m.status === "confirmed");
      setNotice({ tone: "ok", text: `Version ${m.version} confirmed.` });
    } catch (err) {
      const e = err as ApiError;
      if (e.code === "PART_MODEL_INCOMPLETE") {
        const issues = (e.details.issues as GateIssue[] | undefined) ?? [];
        setModel({ ...model, missing_fields: issues, can_confirm: false, status: "blocked_missing_fields" });
        setNotice({
          tone: "error",
          text: `Not confirmed: ${issues.length} problem(s). Each one is shown in red next to its feature or field below.`,
        });
        document.getElementById(firstAnchor(issues))?.scrollIntoView({ behavior: scrollBehavior(), block: "center" });
      } else setNotice({ tone: "error", text: explain(err) });
    } finally {
      setBusy(false);
    }
  }

  // ── render ──────────────────────────────────────────────────────────────
  if (loadError) return <Shell actions={bringBack}><Box tone="error">{loadError}</Box></Shell>;
  if (!drawing || !vocab || (!model && !none)) return <Shell drawing={drawing} actions={bringBack}><p className="text-muted">Loading…</p></Shell>;

  const generating = generatingSince !== null;
  const generateButton = (label: string, primary = true) => (
    <button
      onClick={generate}
      disabled={generating || waiting || busy}
      className={primary ? ui.primary : ui.secondary}
    >
      {generating ? "Generating…" : label}
    </button>
  );
  const progress = generating && (
    <Box tone="info">
      <div className="flex items-center gap-3">
        <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-info/30 border-t-info motion-reduce:hidden" />
        <div className="flex-1">
          <div className="font-medium">
            Generating the part model… {elapsed} s (can take up to {GENERATION_LIMIT_S} s)
          </div>
          <div className="mt-1 h-1.5 overflow-hidden rounded bg-info/15">
            <div className="h-full bg-info transition-all motion-reduce:transition-none" style={{ width: `${Math.min(100, (elapsed / GENERATION_LIMIT_S) * 100)}%` }} />
          </div>
          <div className="mt-1 text-xs">Gemini is grouping the verified facts into features. Keep this page open.</div>
        </div>
      </div>
    </Box>
  );

  if (!model)
    return (
      <Shell drawing={drawing} actions={bringBack}>
        <div className={`${ui.card} p-6 text-center`}>
          <p className="mb-1 font-semibold text-ink">No part model yet</p>
          <p className="mb-4 text-sm text-muted">
            Generate one from the confirmed verification: features, bounding box, material and a stock suggestion.
          </p>
          {generateButton("Generate part model")}
        </div>
        {progress}
        {notice && <Box tone={notice.tone}>{notice.text}</Box>}
      </Shell>
    );

  const part = model.features_json;
  const features = part.features ?? [];
  const issues = model.missing_fields;
  const of = (codes: readonly string[]) => issues.filter((i) => codes.includes(i.code));
  const rotational = new Set(vocab.feature_types.filter((t) => t.rotational).map((t) => t.code));
  const roundPart = features.some((f) => rotational.has(f.type));
  const confirmed = model.status === "confirmed";
  const readOnly = confirmed || generating || waiting;
  const inch = model.generation_notes.find((n) => n.startsWith("Inch drawing"));

  // with both the drawing and the assistant open, the drawing takes the page's place
  // (only a very wide screen has room for all three)
  const both = docked && assistantOpen;
  const lit = (key: string) => (highlight.has(key) ? "rounded-2xl ring-2 ring-info" : "");

  return (
    <div className={assistantOpen ? `bg-canvas ${ASSISTANT_ROOM}` : undefined}>
    <Shell
      drawing={drawing}
      wide
      subtitle={`The features to be machined, and the stock they are cut from. ${confirmed ? "Confirmed" : "Draft"} version ${model.version}.`}
      actions={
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
          {confirmed ? (
            generateButton("Generate new version", false)
          ) : (
            <>
              {generateButton("Regenerate", false)}
              <button
                onClick={confirm}
                disabled={busy || readOnly}
                title={issues.length ? `Blocked: ${issues.map((i) => i.message).join(" · ")}` : undefined}
                className={issues.length ? ui.secondary : ui.primary}
              >
                {busy ? "Working…" : issues.length ? `Confirm (${issues.length} problem${issues.length > 1 ? "s" : ""})` : "Confirm part model"}
              </button>
            </>
          )}
          {/* the next step, once confirmed; not while a new version is being generated */}
          <NextStep step="shop" drawingId={id} shown={confirmed && !generating && !waiting} announce={justDone} />
        </>
      }
    >
      {/* One tree whether the drawing is open or not, so an open form keeps what was typed */}
      <div
        className={
          both
            ? "grid gap-5 min-[1710px]:grid-cols-[minmax(0,1fr)_32.5rem]"
            : docked
              ? "grid gap-5 xl:grid-cols-[minmax(0,1fr)_32.5rem]"
              : undefined
        }
      >
        <div className={`min-w-0 space-y-5 ${docked ? "pin-actions" : ""} ${both ? "xl:hidden min-[1710px]:block" : ""}`}>
          {/* status */}
          <div className={`${ui.card} space-y-1 px-4 py-3 text-[13px]`}>
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge status={model.status} dark />
              <span className="font-semibold text-ink">Part model v{model.version}</span>
              <span className="text-muted">
                from verified version {model.verification_version} · revision {model.revision} · {model.generation_model ?? model.generated_by}
              </span>
            </div>
            {confirmed ? (
              <p className="text-ok">
                Confirmed{model.confirmed_at ? ` on ${when(model.confirmed_at)}` : ""}
                {model.confirmed_by ? ` by ${model.confirmed_by}` : ""}. Read-only.
              </p>
            ) : issues.length > 0 ? (
              <p className="flex items-center gap-1.5 text-error">
                <ErrorIcon />
                <span>
                  <span className="font-semibold">Blocks confirming:</span> {issues.length} problem(s); each is shown in red next to its feature or field.
                </span>
              </p>
            ) : (
              <p className="text-muted">Nothing blocks confirming.</p>
            )}
          </div>

          {progress}
          {waiting && <Box tone="info">Waiting for the other generation to finish…</Box>}
          {notice && <Box tone={notice.tone}>{notice.text}</Box>}
          {inch && (
            <Box tone="warn">
              <b>Inch drawing.</b> {inch.replace(/^Inch drawing:\s*/, "")}
            </Box>
          )}

          {/* with the drawing open, material, box and stock go under the features */}
          <div className={`grid gap-5 ${docked || assistantOpen ? "" : "xl:grid-cols-[1fr_22rem]"}`}>
            <div className="min-w-0 space-y-5">
              <Panel
                title={`Features (${features.length})`}
                issues={of(FIELD_CODES.features)}
                id="panel-features"
                flush
                right={
                  !readOnly && (
                    <button onClick={() => setAdding(draftFrom(null, vocab))} className={ui.headAction}>
                      + Add feature
                    </button>
                  )
                }
              >
                <FeatureTable
                  features={features}
                  issues={issues}
                  warnings={model.warnings ?? []}
                  recesses={part.recesses ?? []}
                  vocab={vocab}
                  facts={facts}
                  roundPart={roundPart}
                  readOnly={readOnly}
                  onPatch={applyPatch}
                  highlight={highlight}
                />
              </Panel>
              {adding && !readOnly && (
                <AddFeatureForm
                  key={JSON.stringify(adding)}
                  initial={adding}
                  vocab={vocab}
                  facts={facts}
                  roundPart={roundPart}
                  onPatch={applyPatch}
                  onClose={() => setAdding(null)}
                />
              )}
              <RejectedFeatures
                rejected={model.rejected_features}
                readOnly={readOnly}
                onAddByHand={(r) => {
                  setAdding(draftFrom(r, vocab, facts));
                  window.scrollTo({ top: 0, behavior: scrollBehavior() });
                }}
              />
              <UnassignedFacts
                refs={part.unassigned_facts ?? []}
                required={part.unassigned_required ?? []}
                setAside={part.set_aside ?? []}
                facts={facts}
                features={features}
                readOnly={readOnly}
                onPatch={applyPatch}
              />
            </div>
            <div className="space-y-5">
              <div className={lit("material")}>
                <MaterialPanel part={part} issues={of(FIELD_CODES.material)} vocab={vocab} readOnly={readOnly} onPatch={applyPatch} />
              </div>
              <div className={lit("bounding_box")}>
                <BoundingBoxPanel
                  key={JSON.stringify(part.bounding_box)}
                  part={part}
                  issues={of(FIELD_CODES.box)}
                  roundPart={roundPart}
                  readOnly={readOnly}
                  onPatch={applyPatch}
                />
              </div>
              <div className={lit("stock")}>
                <StockPanel
                  stock={model.stock_json ?? null}
                  materialCode={part.material?.material_code ?? null}
                  suggestion={suggestion}
                  issues={of(FIELD_CODES.stock)}
                  axisUnclear={issues.some((i) => i.code === "TURNING_AXIS_UNCLEAR")}
                  vocab={vocab}
                  readOnly={readOnly}
                  onPatch={applyPatch}
                  onSuggest={async (allowance) => void (await suggest(allowance))}
                />
              </div>
              <GenerationNotes notes={model.generation_notes.filter((n) => n !== inch)} />
            </div>
          </div>
        </div>
        {docked && (
          <div
            className={`order-first flex max-h-[calc(var(--full-h)*0.7)] min-h-0 flex-col ${
              both
                ? "xl:max-h-[calc(var(--full-h)-var(--app-header-h)-2rem)] min-[1710px]:order-none min-[1710px]:sticky min-[1710px]:top-[calc(var(--app-header-h)+1rem)] min-[1710px]:self-start"
                : "xl:order-none xl:sticky xl:top-[calc(var(--app-header-h)+1rem)] xl:max-h-[calc(var(--full-h)-var(--app-header-h)-2rem)] xl:self-start"
            }`}
          >
            <DrawingSlot drawingId={id} />
          </div>
        )}
      </div>
    </Shell>
    <AssistantPanel<PartAssistantReply>
      title="Assistant"
      about="About this part model."
      open={assistantOpen}
      onOpen={() => setAssistantOpen(true)}
      onClose={() => setAssistantOpen(false)}
      revision={model.revision}
      version={model.version}
      send={(message, history) => askPartModelAssistant(id, message, model.version, model.revision, history)}
      onAccept={accept}
      onHighlight={markRows}
    />
    </div>
  );
}

/** Where the first gate issue is shown (for scrolling after a 409 on confirm). */
function firstAnchor(issues: GateIssue[]): string {
  const first = issues[0];
  if (!first) return "";
  if (first.feature_id) return "panel-features";
  for (const [panel, codes] of Object.entries(FIELD_CODES))
    if ((codes as readonly string[]).includes(first.code))
      return {
        material: "panel-material",
        box: "panel-bounding-box",
        features: "panel-features",
        stock: "panel-stock",
        facts: "panel-unassigned",
      }[panel]!;
  return "";
}

function Shell({
  drawing,
  wide,
  subtitle,
  actions,
  children,
}: {
  drawing?: Drawing | null;
  wide?: boolean;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className={ui.page}>
      <main className={`${ui.content} ${BUTTON_ROOM} ${wide ? "" : "!max-w-3xl"}`}>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-4">
          <div className="min-w-0 flex-1 basis-80 space-y-1.5">
            <Link href={drawing ? `/part-models?project=${drawing.project_id}` : "/part-models"} className="text-[13px] text-muted transition-colors duration-200 ease-out hover:text-ink">
              ← Part models
            </Link>
            <h1 className={ui.title}>Part model</h1>
            <p className={ui.subtitle}>
              {subtitle ?? "The features to be machined, and the stock they are cut from."}
            </p>
            {drawing && (
              <p className="text-xs text-muted">
                {drawing.file_name} · <span className="font-mono">{drawing.drawing_id}</span> ·{" "}
                <Link href={`/drawings/${drawing.drawing_id}`} className={ui.link}>verified data</Link>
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
