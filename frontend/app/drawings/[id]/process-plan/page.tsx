"use client";

/**
 * Module 4 process plan screen, on the dark Figma design ("Process plan" frame): create a
 * plan from the confirmed part model, see its setups and steps, edit (change a tool, move or
 * delete a step), approve with every review item acknowledged, versions, and the process
 * sheet PDF of an approved version. Any version can be given a name (PlanName).
 *
 * States: no plan yet (Create) · draft (editable) · approved (locked; an edit makes the next
 * draft; PDF) · an older or discarded version (read-only). Notices: the part-model version
 * used and a newer draft or confirmed one; tool availability changed since planning.
 *
 * The backend owns every rule: this page sends one edit at a time with the revision it last
 * saw and shows what comes back. No RPM / feed, cost or machining time (not in v1).
 *
 * Layout (docs/design/figma-design-notes.md): title row with the actions (the design's "Edit
 * steps" and "Approve plan"; the others are kept beside them; once approved, the page stays and
 * the next-step button "Go to report" takes Approve's place), then the plan header, notices,
 * how many items need review, one card per setup, and the "Needs review" list (the design's
 * "Check before approving" box, below the steps). "Edit steps" shows the edit controls.
 *
 * The plan chat (Phase F, ChatPanel) is folded away by default (a small icon). Open, it is a
 * panel down the right of the page that starts below the title row (and never above the app
 * header), so it never covers the Approve button; on screens wide enough for the page and the panel side by side, the page
 * moves left to make room, so the step table is not narrowed.
 */

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import SheetLink from "@/components/SheetLink";
import { describeError, type Tone } from "@/components/part-model/ui";
import ApproveDialog from "@/components/process-plan/ApproveDialog";
import ChatPanel from "@/components/process-plan/ChatPanel";
import PlanName from "@/components/process-plan/PlanName";
import { buttonCls, when } from "@/components/process-plan/parts";
import ReviewPanel, { ReviewSummary } from "@/components/process-plan/ReviewPanel";
import StepTable from "@/components/process-plan/StepTable";
import StatusBadge from "@/components/StatusBadge";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { InfoIcon, OkIcon } from "@/components/ui/icons";
import NextStep from "@/components/ui/NextStep";
import { stepsChanged } from "@/components/shell/stepRules";
import { BUTTON_ROOM } from "@/components/assistant/AssistantButton";
import { askConfirm } from "@/components/ui/ConfirmDialog";
import {
  ApiError,
  approvePlan,
  createPlan,
  discardPlan,
  editPlan,
  getPlan,
  getPlanVersion,
  listPlanVersions,
  renamePlan,
  sheetUrl,
  type ChatAccepted,
  type PlanEdit,
  type ProcessPlan,
  type VersionSummary,
} from "@/lib/api/processPlan";

type Notice = { tone: Tone; text: React.ReactNode } | null;

const PLAN_STATUS: Record<string, { cls: string; text: string }> = {
  draft: { cls: "border-line bg-line text-ink", text: "Draft" },
  approved: { cls: "border-ok/40 text-ok", text: "Approved" },
  discarded: { cls: "border-line text-muted line-through", text: "Discarded" },
};

export default function ProcessPlanPage() {
  const { id } = useParams<{ id: string }>();
  const [latest, setLatest] = useState<ProcessPlan | null>(null);
  const [shown, setShown] = useState<ProcessPlan | null>(null);
  const [versions, setVersions] = useState<VersionSummary[]>([]);
  const [none, setNone] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [busy, setBusy] = useState(false);
  const [approving, setApproving] = useState(false);
  // the user's own approval has just finished this step: NextStep tells them
  const [justApproved, setJustApproved] = useState(false);
  const [fresh, setFresh] = useState<Set<string>>(new Set());
  const [chatOpen, setChatOpen] = useState(false);
  const [proposed, setProposed] = useState<string[]>([]);
  const [chatChanged, setChatChanged] = useState<Set<string>>(new Set());
  const [editing, setEditing] = useState(false);
  const [chatTop, setChatTop] = useState(0);
  const titleRow = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    // "Open" on the Report page asks for one version (?version=N)
    const asked = Number(new URLSearchParams(window.location.search).get("version")) || null;
    try {
      const plan = await getPlan(id);
      setLatest(plan);
      setShown(asked && asked !== plan.version ? await getPlanVersion(id, asked).catch(() => plan) : plan);
      setNone(false);
      setVersions(await listPlanVersions(id));
    } catch (e) {
      if (e instanceof ApiError && e.code === "PROCESS_PLAN_NOT_FOUND") {
        setNone(true);
        setLatest(null);
        const all = await listPlanVersions(id).catch(() => []);
        setShown(asked && all.some((v) => v.version === asked) ? await getPlanVersion(id, asked).catch(() => null) : null);
        setVersions(all);
      } else setLoadError(describeError(e));
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [id, load]);

  // the open chat starts below the title row, or below the app header once the row has
  // scrolled away (measured in window pixels, set in the zoomed page's: see --ui-scale)
  useEffect(() => {
    const row = titleRow.current;
    if (!chatOpen || !row) return;
    let frame = 0;
    const measure = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const z = row.currentCSSZoom || 1;
        const appHeader = document.getElementById("app-header")?.getBoundingClientRect().bottom ?? 0;
        setChatTop(Math.round(Math.max(0, appHeader / z, row.getBoundingClientRect().bottom / z + 12)));
      });
    };
    measure();
    const resized = new ResizeObserver(measure);
    resized.observe(row);
    window.addEventListener("scroll", measure, { passive: true });
    window.addEventListener("resize", measure);
    return () => {
      cancelAnimationFrame(frame);
      resized.disconnect();
      window.removeEventListener("scroll", measure);
      window.removeEventListener("resize", measure);
    };
  }, [chatOpen, shown]);

  // older links open this page at the plan versions (#plan-versions)
  const loaded = !!shown;
  useEffect(() => {
    if (!loaded) return;
    const go = () => {
      if (window.location.hash === "#plan-versions") document.getElementById("plan-versions")?.scrollIntoView({ block: "start" });
    };
    go();
    window.addEventListener("hashchange", go);
    return () => window.removeEventListener("hashchange", go);
  }, [loaded]);

  /** Runs a change; true when it worked. */
  async function act(run: () => Promise<ProcessPlan | void>, ok?: string): Promise<boolean> {
    setBusy(true);
    setNotice(null);
    setJustApproved(false);
    try {
      const plan = await run();
      stepsChanged(); // an approved plan opens Report
      if (plan) {
        setLatest(plan);
        setShown(plan);
        setNone(false);
        setVersions(await listPlanVersions(id));
      }
      if (ok) setNotice({ tone: "ok", text: ok });
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.code === "STALE_REVISION") {
        await load();
        setNotice({ tone: "warn", text: "Someone else changed this plan in the meantime. It has been reloaded; please check it and try again." });
      } else setNotice({ tone: "error", text: describeError(e) });
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function showVersion(v: number) {
    if (shown && v === shown.version) return;
    setChatChanged(new Set());
    await act(async () => {
      const plan = await getPlanVersion(id, v);
      setShown(plan);
    });
  }

  // not through act's "a plan came back": that would take a renamed older version as the latest
  function rename(version: number, name: string): Promise<boolean> {
    return act(async () => {
      const plan = await renamePlan(id, version, name);
      setShown(plan);
      setLatest((l) => (l?.version === plan.version ? plan : l));
      setVersions(await listPlanVersions(id));
    });
  }

  const draft = versions.find((v) => v.status === "draft");
  const latestApproved = Math.max(0, ...versions.filter((v) => v.status === "approved").map((v) => v.version));
  const nextVersion = Math.max(0, ...versions.map((v) => v.version)) + 1;
  const editable =
    !!shown && (shown.status === "draft" || (shown.status === "approved" && !draft && shown.version === latestApproved));
  const viewingOld = !!shown && !!latest && shown.version !== latest.version;
  const canEdit = editable && !viewingOld;
  const editMode = editing && canEdit;

  async function edit(e: PlanEdit, describe: string) {
    if (!shown) return;
    if (shown.status === "approved") {
      const ok = await askConfirm(`Edit approved v${shown.version}? It stays as it is: this edit creates draft v${nextVersion}.`, { confirmLabel: "Continue" });
      if (!ok) return;
    }
    const before = new Set(shown.review_items.map((i) => i.id));
    setChatChanged(new Set());
    act(async () => {
      const plan = await editPlan(id, shown, e);
      setFresh(new Set(plan.review_items.filter((i) => !before.has(i.id)).map((i) => i.id)));
      const raised = plan.edit_log[plan.edit_log.length - 1]?.warnings_raised ?? [];
      setNotice(
        raised.length
          ? { tone: "warn", text: <>Done: {describe}. This edit raised {raised.length} warning(s): {raised.join(" · ")}</> }
          : { tone: "ok", text: `Done: ${describe}.` },
      );
      return plan;
    });
  }

  async function chatAccepted(result: ChatAccepted) {
    setLatest(result.plan);
    setShown(result.plan);
    setChatChanged(new Set(result.rows.map((r) => r.step_key)));
    const n = result.edits_applied;
    setNotice({ tone: "ok", text: `Saved from the chat: ${n} tool change${n === 1 ? "" : "s"} in draft v${result.plan.version} (marked in the table).` });
    setVersions(await listPlanVersions(id).catch(() => versions));
  }

  // ── rendering ───────────────────────────────────────────────────────────
  const subtitle = !shown
    ? null
    : shown.status === "draft"
      ? `Draft version ${shown.version}. Review each step, then approve.`
      : shown.status === "approved"
        ? `Approved version ${shown.version}.`
        : `Discarded version ${shown.version}.`;

  const actions = shown && (
    <>
      {shown.status === "draft" && (
        <button
          className={ui.secondary}
          disabled={busy}
          onClick={async () => (await askConfirm(`Discard draft v${shown.version}? It is kept as discarded and its number is not reused.`)) && act(() => discardPlan(id, shown), `Draft v${shown.version} discarded.`).then(load)}
        >
          Discard draft
        </button>
      )}
      {shown.status === "approved" && !draft && !viewingOld && (
        <button className={ui.secondary} disabled={busy} onClick={async () => (await askConfirm("Plan again from the latest confirmed part model? This makes a new draft; the approved version stays.")) && act(() => createPlan(id), "New draft planned.")}>
          Plan again
        </button>
      )}
      {canEdit && (
        <button className={`${ui.secondary} ${editMode ? "border-accent" : ""}`} aria-pressed={editMode} onClick={() => setEditing((e) => !e)}>
          {editMode ? "Done editing" : "Edit steps"}
        </button>
      )}
      {shown.status === "draft" && (
        <button className={ui.primary} disabled={busy} onClick={() => setApproving(true)}>
          Approve plan
        </button>
      )}
      {shown.status === "approved" && (
        <SheetLink href={sheetUrl(id, shown.version)} className={ui.secondary}>
          Download process sheet (PDF)
        </SheetLink>
      )}
      <NextStep step="report" drawingId={id} shown={shown.status === "approved"} announce={justApproved} />
    </>
  );

  const header = (
    <div ref={titleRow} className="flex flex-wrap items-center gap-x-3 gap-y-4">
      <div className="min-w-0 flex-1 basis-80 space-y-1.5">
        <nav className="flex flex-wrap items-center gap-2 text-[13px] text-muted" aria-label="Breadcrumb">
          <Link href={`/drawings/${id}/part-model`} className="transition-colors duration-200 ease-out hover:text-ink">
            ← Part model
          </Link>
        </nav>
        <h1 className={ui.title}>Process plan</h1>
        {subtitle && <p className={ui.subtitle}>{subtitle}</p>}
      </div>
      <div className="ml-auto flex max-w-full flex-wrap items-center justify-end gap-3">
        {actions}
      </div>
    </div>
  );

  if (loadError) {
    return (
      <div className={ui.page}>
        <main className={ui.content}>
          {header}
          <Callout tone="error">{loadError}</Callout>
        </main>
      </div>
    );
  }
  if (!shown && !none) {
    return (
      <div className={ui.page}>
        <main className={ui.content}>
          {header}
          <p className="text-sm text-muted">Loading…</p>
        </main>
      </div>
    );
  }

  return (
    <div className={ui.page}>
      <div className={`transition-[padding] duration-200 ease-out motion-reduce:transition-none ${chatOpen && shown ? "min-[1512px]:pr-[440px]" : ""}`}>
        <main className={`${ui.content} ${BUTTON_ROOM}`}>
          {header}
          {notice && <Callout tone={notice.tone} label={notice.tone === "ok" ? "" : undefined}>{notice.text}</Callout>}

          {none && (
            <section className={`${ui.card} space-y-4 p-5 text-sm`}>
              <p className="text-ink">
                {versions.length > 0
                  ? "Every plan version of this drawing was discarded."
                  : "No process plan has been made for this drawing yet."}{" "}
                <span className="text-muted">
                  A plan is made from the drawing&apos;s latest confirmed part model, with the tools of your shop.
                </span>
              </p>
              <button className={ui.primary} disabled={busy} onClick={() => act(() => createPlan(id), "Plan created.")}>
                {busy ? "Planning…" : "Create plan"}
              </button>
            </section>
          )}

          {shown && (
            <>
              <section id="plan-versions" className={`${ui.card} flex scroll-mt-[calc(var(--app-header-h)+1rem)] flex-wrap items-center justify-between gap-3 px-4 py-3 text-[13px]`}>
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-semibold ${PLAN_STATUS[shown.status]?.cls ?? "border-line text-muted"}`}>
                      {shown.status === "approved" && <OkIcon />}
                      {PLAN_STATUS[shown.status]?.text ?? shown.status}
                    </span>
                    <PlanName
                      key={shown.version}
                      version={shown.version}
                      name={shown.name}
                      busy={busy}
                      onSave={(name) => rename(shown.version, name)}
                    />
                    {shown.based_on_version && <span className="text-muted">(edited from v{shown.based_on_version})</span>}
                    <span className="text-muted">
                      · shop {shown.shop_code} · material {shown.plan.material_code ?? "not known"}
                      {shown.plan.iso_group ? ` (ISO ${shown.plan.iso_group})` : ""}
                    </span>
                  </div>
                  <div className="text-xs text-muted">
                    Planned {when(shown.planned_at)}
                    {shown.created_by ? ` by ${shown.created_by}` : ""} · tool status as of {when(shown.availability_as_of) || "not known"}
                    {shown.approval && ` · approved by ${shown.approval.approved_by} on ${when(shown.approval.approved_at)}`}
                    {shown.discarded_at && ` · discarded ${when(shown.discarded_at)}${shown.discarded_by ? ` by ${shown.discarded_by}` : ""}`}
                  </div>
                </div>
                <label className={`flex items-center gap-2 ${ui.label}`}>
                  Version
                  <select className={ui.input} value={shown.version} disabled={busy} onChange={(e) => showVersion(Number(e.target.value))}>
                    {versions.map((v) => (
                      <option key={v.version} value={v.version}>
                        v{v.version}
                        {v.name ? ` · ${v.name}` : ""} · {v.status}
                        {v.approved_by ? ` · ${v.approved_by}` : ""}
                      </option>
                    ))}
                  </select>
                </label>
              </section>

              {viewingOld && (
                <Callout tone="info">
                  You are looking at v{shown.version} ({shown.status}), which is not the latest. It is read-only.{" "}
                  <button className={ui.link} onClick={() => latest && setShown(latest)}>Show v{latest?.version}</button>
                </Callout>
              )}
              {shown.status === "approved" && canEdit && (
                <Callout tone="info">
                  This version is approved and locked. An edit (Edit steps) creates draft v{nextVersion}; v{shown.version} stays unchanged.
                </Callout>
              )}

              <Notices plan={shown} hasDraft={!!draft} />
              <ReviewSummary plan={shown} fresh={fresh} />
              <StepTable
                drawingId={id}
                plan={shown}
                items={shown.status === "approved" && shown.approval ? shown.approval.acknowledged : shown.review_items}
                editable={editMode}
                busy={busy}
                onEdit={edit}
                proposed={chatOpen ? new Set(proposed) : undefined}
                changed={chatChanged}
              />
              <ReviewPanel plan={shown} fresh={fresh} />
              {shown.edit_log.length > 0 && (
                <details className={`${ui.card} px-4 py-3 text-xs text-muted`}>
                  <summary className="cursor-pointer text-sm font-semibold text-ink">Edit history ({shown.edit_log.length})</summary>
                  <ul className="mt-2 space-y-1">
                    {shown.edit_log.map((e, n) => (
                      <li key={n}>
                        {when(e.at)} · {e.by ?? "anonymous"} · {e.op} {e.step}
                        {(e.warnings_raised ?? []).length > 0 && <span className="text-caution"> · ⚠ raised: {e.warnings_raised?.join("; ")}</span>}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </>
          )}

          {approving && shown && (
            <ApproveDialog
              plan={shown}
              busy={busy}
              onCancel={() => setApproving(false)}
              onApprove={(acknowledged) => {
                const v = shown.version;
                act(() => approvePlan(id, shown, acknowledged), `v${v} approved. The process sheet can be downloaded.`).then((ok) => {
                  setApproving(false);
                  setEditing(false);
                  if (ok) setJustApproved(true);
                });
              }}
            />
          )}
        </main>
      </div>
      {shown && (
        <ChatPanel
          drawingId={id}
          plan={shown}
          canAccept={canEdit}
          open={chatOpen}
          top={chatTop}
          onOpen={() => setChatOpen(true)}
          onClose={() => setChatOpen(false)}
          onHighlight={setProposed}
          onAccepted={chatAccepted}
          onStale={load}
        />
      )}
    </div>
  );
}

function Notices({ plan, hasDraft }: { plan: ProcessPlan; hasDraft: boolean }) {
  const differ = Object.entries(plan.live_statuses ?? {}).filter(
    ([key, status]) => plan.plan.steps.find((s) => s.step_key === key)?.status !== status,
  ).length;
  const newer = plan.newer_draft_part_model;
  return (
    <>
      <section className="flex gap-2.5 rounded-[10px] border border-info/30 bg-info/[0.06] px-4 py-3 text-sm text-ink" aria-label="Notes">
        <InfoIcon className="mt-0.5 text-base text-info" />
        <div className="min-w-0 flex-1 space-y-1">
          <p>
            Planned from part model v{plan.part_model_version} (confirmed).
            {newer && (
              <>
                {" "}
                <b>
                  v{newer.version} is {newer.status === "draft" ? "a draft" : <StatusBadge status={newer.status} dark />} and is not used
                </b>{" "}
                until it is confirmed.
              </>
            )}
          </p>
          {plan.availability_changed_at && (
            <p>
              ⟳ Tool availability in {plan.shop_code} changed on {when(plan.availability_changed_at)}, after this plan was made
              ({when(plan.availability_as_of) || "no earlier change"}).{" "}
              {differ > 0
                ? `${differ} step(s) would now have a different status (marked ⟳). The plan keeps its statuses; change the tool on those steps or plan again.`
                : "No step's status would change."}
            </p>
          )}
        </div>
      </section>
      {plan.part_model_outdated && (
        <Callout tone="warn">
          Part model v{plan.latest_part_model_version} is confirmed and newer: this plan may not match the part.{" "}
          {plan.status === "draft"
            ? "Discard this draft and create a new plan, or acknowledge it at approval."
            : hasDraft
              ? "A draft exists: finish or discard it first."
              : "Use \"Plan again\" to plan from it."}
        </Callout>
      )}
    </>
  );
}
