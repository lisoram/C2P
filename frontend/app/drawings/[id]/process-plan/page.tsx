"use client";

/**
 * Module 4 process plan screen (interim UI, same approach as the part-model page): create a
 * plan from the confirmed part model, see its setups and steps, edit (change a tool, move or
 * delete a step), approve with every review item acknowledged, versions, and the process
 * sheet PDF of an approved version.
 *
 * States: no plan yet (Create) · draft (editable) · approved (locked; an edit makes the next
 * draft; PDF) · an older or discarded version (read-only). Notices: the part-model version
 * used and a newer draft or confirmed one; tool availability changed since planning.
 *
 * The backend owns every rule: this page sends one edit at a time with the revision it last
 * saw and shows what comes back. No RPM / feed, cost or machining time (not in v1).
 *
 * The plan chat (Phase F, ChatPanel) is folded away by default (a small icon). Open, it is a
 * panel over the right of the page; on screens wide enough for the page and the panel side by
 * side, the page moves left to make room, so the step table is never narrowed.
 */

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Box, describeError, type Tone } from "@/components/part-model/ui";
import ApproveDialog from "@/components/process-plan/ApproveDialog";
import ChatPanel from "@/components/process-plan/ChatPanel";
import { buttonCls, when } from "@/components/process-plan/parts";
import ReviewPanel from "@/components/process-plan/ReviewPanel";
import StepTable from "@/components/process-plan/StepTable";
import NamePrompt, { ANONYMOUS, useUserName } from "@/components/shop/NamePrompt";
import StatusBadge from "@/components/StatusBadge";
import { getDrawing, type Drawing } from "@/lib/api";
import {
  ApiError,
  approvePlan,
  createPlan,
  discardPlan,
  editPlan,
  getPlan,
  getPlanVersion,
  listPlanVersions,
  sheetUrl,
  type ChatAccepted,
  type PlanEdit,
  type ProcessPlan,
  type VersionSummary,
} from "@/lib/api/processPlan";

type Notice = { tone: Tone; text: React.ReactNode } | null;

const PLAN_STATUS: Record<string, string> = {
  draft: "border-amber-300 bg-amber-50 text-amber-800",
  approved: "border-green-300 bg-green-50 text-green-800",
  discarded: "border-slate-300 bg-slate-100 text-slate-500",
};

export default function ProcessPlanPage() {
  const { id } = useParams<{ id: string }>();
  const [name, saveName, nameLoaded] = useUserName();
  const [drawing, setDrawing] = useState<Drawing | null>(null);
  const [latest, setLatest] = useState<ProcessPlan | null>(null);
  const [shown, setShown] = useState<ProcessPlan | null>(null);
  const [versions, setVersions] = useState<VersionSummary[]>([]);
  const [none, setNone] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [busy, setBusy] = useState(false);
  const [approving, setApproving] = useState(false);
  const [fresh, setFresh] = useState<Set<string>>(new Set());
  const [chatOpen, setChatOpen] = useState(false);
  const [proposed, setProposed] = useState<string[]>([]);
  const [chatChanged, setChatChanged] = useState<Set<string>>(new Set());
  const by = name && name !== ANONYMOUS ? name : undefined;

  const load = useCallback(async () => {
    try {
      const plan = await getPlan(id);
      setLatest(plan);
      setShown(plan);
      setNone(false);
      setVersions(await listPlanVersions(id));
    } catch (e) {
      if (e instanceof ApiError && e.code === "PROCESS_PLAN_NOT_FOUND") {
        setNone(true);
        setLatest(null);
        setShown(null);
        setVersions(await listPlanVersions(id).catch(() => []));
      } else setLoadError(describeError(e));
    }
  }, [id]);

  useEffect(() => {
    getDrawing(id).then(setDrawing).catch(() => undefined);
    load();
  }, [id, load]);

  async function act(run: () => Promise<ProcessPlan | void>, ok?: string) {
    setBusy(true);
    setNotice(null);
    try {
      const plan = await run();
      if (plan) {
        setLatest(plan);
        setShown(plan);
        setNone(false);
        setVersions(await listPlanVersions(id));
      }
      if (ok) setNotice({ tone: "ok", text: ok });
    } catch (e) {
      if (e instanceof ApiError && e.code === "STALE_REVISION") {
        await load();
        setNotice({ tone: "warn", text: "Someone else changed this plan in the meantime. It has been reloaded; please check it and try again." });
      } else setNotice({ tone: "error", text: describeError(e) });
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

  const draft = versions.find((v) => v.status === "draft");
  const latestApproved = Math.max(0, ...versions.filter((v) => v.status === "approved").map((v) => v.version));
  const nextVersion = Math.max(0, ...versions.map((v) => v.version)) + 1;
  const editable =
    !!shown && (shown.status === "draft" || (shown.status === "approved" && !draft && shown.version === latestApproved));
  const viewingOld = !!shown && !!latest && shown.version !== latest.version;

  function edit(e: PlanEdit, describe: string) {
    if (!shown) return;
    if (shown.status === "approved") {
      const ok = window.confirm(`v${shown.version} is approved and stays as it is. This edit creates draft v${nextVersion}. Continue?`);
      if (!ok) return;
    }
    const before = new Set(shown.review_items.map((i) => i.id));
    setChatChanged(new Set());
    act(async () => {
      const plan = await editPlan(id, shown, e, by);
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

  async function chatAccepted(result: ChatAccepted, editedBy: string) {
    if (editedBy && editedBy !== name) saveName(editedBy);
    setLatest(result.plan);
    setShown(result.plan);
    setChatChanged(new Set(result.rows.map((r) => r.step_key)));
    const n = result.edits_applied;
    setNotice({ tone: "ok", text: `Saved from the chat: ${n} tool change${n === 1 ? "" : "s"} in draft v${result.plan.version} (marked in the table).` });
    setVersions(await listPlanVersions(id).catch(() => versions));
  }

  // ── rendering ───────────────────────────────────────────────────────────
  const header = (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <Link href={`/drawings/${id}/part-model`} className="text-sm text-blue-700 hover:underline">
          ← Part model
        </Link>
        <h1 className="text-2xl font-bold text-slate-900">
          Process plan <span className="text-slate-500">· {drawing?.file_name ?? id}</span>
        </h1>
      </div>
      <NamePrompt name={name} loaded={nameLoaded} onSave={saveName} />
    </div>
  );

  if (loadError) {
    return (
      <main className="mx-auto max-w-7xl space-y-4 p-6">
        {header}
        <Box tone="error">{loadError}</Box>
      </main>
    );
  }
  if (!shown && !none) {
    return (
      <main className="mx-auto max-w-7xl space-y-4 p-6">
        {header}
        <p className="text-slate-500">Loading…</p>
      </main>
    );
  }

  return (
    <div className={chatOpen && shown ? "min-[1780px]:pr-[480px]" : ""}>
      <main className="mx-auto max-w-7xl space-y-4 p-6">
        {header}
        {notice && <Box tone={notice.tone}>{notice.text}</Box>}

        {none && (
          <section className="space-y-2 rounded-xl border bg-white p-4 text-sm shadow-sm">
            <p className="text-slate-700">
              {versions.length > 0
                ? "Every plan version of this drawing was discarded."
                : "No process plan has been made for this drawing yet."}{" "}
              A plan is made from the drawing&apos;s latest confirmed part model, with the tools of the shared shop.
            </p>
            <button className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-40" disabled={busy} onClick={() => act(() => createPlan(id, by), "Plan created.")}>
              {busy ? "Planning…" : "Create plan"}
            </button>
          </section>
        )}

        {shown && (
          <>
            <section className="flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-white p-4 text-sm shadow-sm">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className={`rounded-full border px-2 py-0.5 text-xs font-semibold uppercase ${PLAN_STATUS[shown.status]}`}>{shown.status}</span>
                  <span className="font-semibold">Plan v{shown.version}</span>
                  {shown.based_on_version && <span className="text-slate-500">(edited from v{shown.based_on_version})</span>}
                  <span className="text-slate-500">
                    · shop {shown.shop_code} · material {shown.plan.material_code ?? "not known"}
                    {shown.plan.iso_group ? ` (ISO ${shown.plan.iso_group})` : ""}
                  </span>
                </div>
                <div className="text-xs text-slate-500">
                  Planned {when(shown.planned_at)}
                  {shown.created_by ? ` by ${shown.created_by}` : ""} · tool status as of {when(shown.availability_as_of) || "not known"}
                  {shown.approval && ` · approved by ${shown.approval.approved_by} on ${when(shown.approval.approved_at)}`}
                  {shown.discarded_at && ` · discarded ${when(shown.discarded_at)}${shown.discarded_by ? ` by ${shown.discarded_by}` : ""}`}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <label className="text-xs text-slate-600">
                  Version{" "}
                  <select className="rounded border border-slate-300 px-1 py-0.5 text-sm" value={shown.version} disabled={busy} onChange={(e) => showVersion(Number(e.target.value))}>
                    {versions.map((v) => (
                      <option key={v.version} value={v.version}>
                        v{v.version} · {v.status}
                        {v.approved_by ? ` · ${v.approved_by}` : ""}
                      </option>
                    ))}
                  </select>
                </label>
                {shown.status === "approved" && (
                  <a href={sheetUrl(id, shown.version)} className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700">
                    Download process sheet (PDF)
                  </a>
                )}
                {shown.status === "draft" && (
                  <>
                    <button
                      className={buttonCls}
                      disabled={busy}
                      onClick={() => window.confirm(`Discard draft v${shown.version}? It is kept as discarded and its number is not reused.`) && act(() => discardPlan(id, shown, by), `Draft v${shown.version} discarded.`).then(load)}
                    >
                      Discard draft
                    </button>
                    <button className="rounded-md bg-green-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-green-500 disabled:opacity-40" disabled={busy} onClick={() => setApproving(true)}>
                      Approve v{shown.version}…
                    </button>
                  </>
                )}
                {shown.status === "approved" && !draft && !viewingOld && (
                  <button className={buttonCls} disabled={busy} onClick={() => window.confirm("Plan again from the latest confirmed part model? This makes a new draft; the approved version stays.") && act(() => createPlan(id, by), "New draft planned.")}>
                    Plan again
                  </button>
                )}
              </div>
            </section>

            {viewingOld && (
              <Box tone="info">
                You are looking at v{shown.version} ({shown.status}), which is not the latest. It is read-only.{" "}
                <button className="underline" onClick={() => latest && setShown(latest)}>Show v{latest?.version}</button>
              </Box>
            )}
            {shown.status === "approved" && editable && (
              <Box tone="info">This version is approved and locked. An edit below creates draft v{nextVersion}; v{shown.version} stays unchanged.</Box>
            )}

            <Notices plan={shown} hasDraft={!!draft} />
            <ReviewPanel plan={shown} fresh={fresh} />
            <StepTable
              drawingId={id}
              plan={shown}
              items={shown.status === "approved" && shown.approval ? shown.approval.acknowledged : shown.review_items}
              editable={editable && !viewingOld}
              busy={busy}
              onEdit={edit}
              proposed={chatOpen ? new Set(proposed) : undefined}
              changed={chatChanged}
              />
            {shown.edit_log.length > 0 && (
              <details className="rounded-xl border bg-white p-3 text-xs text-slate-600 shadow-sm">
                <summary className="cursor-pointer font-medium text-slate-800">Edit history ({shown.edit_log.length})</summary>
                <ul className="mt-2 space-y-1">
                  {shown.edit_log.map((e, n) => (
                    <li key={n}>
                      {when(e.at)} · {e.by ?? "anonymous"} · {e.op} {e.step}
                      {(e.warnings_raised ?? []).length > 0 && <span className="text-amber-800"> · raised: {e.warnings_raised?.join("; ")}</span>}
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
            name={by ?? ""}
            busy={busy}
            onCancel={() => setApproving(false)}
            onApprove={(who, acknowledged) => {
              if (who !== name) saveName(who);
              act(() => approvePlan(id, shown, who, acknowledged), `v${shown.version} approved. The process sheet can be downloaded.`).then(() => setApproving(false));
            }}
          />
        )}
      </main>
      {shown && (
        <ChatPanel
          drawingId={id}
          plan={shown}
          canAccept={editable && !viewingOld}
          name={by ?? ""}
          open={chatOpen}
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
    <section className="space-y-1 rounded-xl border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900">
      <p>
        Planned from part model v{plan.part_model_version} (confirmed).
        {newer && (
          <>
            {" "}
            <b>
              v{newer.version} is {newer.status === "draft" ? "a draft" : <StatusBadge status={newer.status} />} and is not used
            </b>{" "}
            until it is confirmed.
          </>
        )}
      </p>
      {plan.part_model_outdated && (
        <p className="font-semibold text-red-800">
          ▲ Part model v{plan.latest_part_model_version} is confirmed and newer: this plan may not match the part.{" "}
          {plan.status === "draft"
            ? "Discard this draft and create a new plan, or acknowledge it at approval."
            : hasDraft
              ? "A draft exists: finish or discard it first."
              : "Use \"Plan again\" to plan from it."}
        </p>
      )}
      {plan.availability_changed_at && (
        <p>
          ⟳ Tool availability in {plan.shop_code} changed on {when(plan.availability_changed_at)}, after this plan was made
          ({when(plan.availability_as_of) || "no earlier change"}).{" "}
          {differ > 0
            ? `${differ} step(s) would now have a different status (marked ⟳). The plan keeps its statuses; change the tool on those steps or plan again.`
            : "No step's status would change."}
        </p>
      )}
    </section>
  );
}
