"use client";

/**
 * The plan assistant (Module 4 Phase F5) on the process plan screen: the user only types. Each
 * message goes to chat/converse with the earlier exchanges of this chat (at most 6, oldest
 * first; the backend uses them only to work out what the message means, e.g. "that tool").
 * The backend's lookups give every fact, and its checks decide whether the assistant's reply
 * is shown; every proposal and warning is built by code.
 *
 * Folded away: a small assistant icon at the bottom right. Open: a panel down the right side,
 * from `top` (below the page's title row, so the Approve button is never covered) to the
 * bottom, with the messages, one text box, Send and Close. The chat lives only while the page is open
 * (the panel stays mounted while folded away).
 *
 * One answer per message: a grey "Looked up: …" line, then the assistant's checked reply (AI
 * summary); when there is none, the backend's note and a short form of the facts. Under it, the
 * lines code writes itself (a proposal's sentence, the complete list of review items). Every fact
 * looked up is behind "Show details". A proposal shows its table with Accept (AcceptDialog
 * confirms every row; a 409 saves nothing and offers "Ask again"). Errors are shown in plain
 * words, the technical one behind "Show details".
 *
 * Styling: chatStyle.ts only.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import {
  acceptChat,
  ApiError,
  askChat,
  converseChat,
  type ChatAccepted,
  type ChatAnswer,
  type ChatAsk,
  type ChatConversed,
  type ChatTurn,
  type ProcessPlan,
} from "@/lib/api/processPlan";

import AcceptDialog from "./AcceptDialog";
import { chat } from "./chatStyle";
import ProposalTable from "./ProposalTable";

const MAX_MESSAGE = 300; // ChatConverse.message
const HISTORY_TURNS = 6; // ChatConverse.history
const HISTORY_REPLY = 1500; // ChatTurn.reply

type Problem = { text: string; detail?: string };

type Entry = {
  id: number;
  /** The message as typed (also the edit-log note when its proposal is accepted). */
  text: string;
  againOf?: boolean;
  pending?: boolean;
  /** The assistant's answer (chat/converse). */
  result?: ChatConversed;
  /** The proposal's question and answer: from the assistant, or asked again. */
  ask?: ChatAsk;
  answer?: ChatAnswer;
  problem?: Problem;
  /** Accepted: what was saved. */
  saved?: string;
  /** Accept refused because the plan or the shop changed: nothing saved. */
  refused?: boolean;
};

/** An error in plain words; the technical one goes behind "Show details". */
function plainError(e: unknown): Problem {
  if (!(e instanceof ApiError)) return { text: "Something went wrong. Nothing was changed. Please try again." };
  const detail = `${e.code} (HTTP ${e.status}): ${e.message}`;
  if (e.status === 0)
    return { text: "I can't reach the server just now. Check that it is running, then try again.", detail };
  if (e.status === 404 && (e.code === "HTTP_404" || e.message === "Not Found"))
    return {
      text: "The assistant isn't available on this server. It may be running an older version of Rocetri.",
      detail,
    };
  if (e.status === 404) return { text: "This plan version wasn't found. Reload the page and try again.", detail };
  if (e.status === 409) return { text: "The plan changed in the meantime. Reload the page and try again.", detail };
  if (e.status === 422) return { text: "I couldn't send that message. Try writing it more simply.", detail };
  if (e.status >= 500)
    return { text: "Something went wrong on the server. Nothing was changed. Please try again.", detail };
  return { text: "Something went wrong. Nothing was changed. Please try again.", detail };
}

/** A code answer asked again, short: without the methods not used and the tool's place in the
 * search (both stay behind "Show details"), at most 4 lines. */
function shortAnswer(a: ChatAnswer): string[] {
  return a.answer.filter((l) => !/^Not used:/.test(l) && !/^Of the tools the search finds/.test(l)).slice(0, 4);
}

/** What the screen showed for an exchange, in one line: the earlier exchanges sent with a new
 * message. */
function shownText(e: Entry): string | null {
  const r = e.result;
  const text = r
    ? [r.reply ?? [r.note, ...(r.short ?? [])].filter(Boolean).join(" "), ...(r.code_lines ?? [])]
        .filter(Boolean)
        .join(" ")
    : e.answer
      ? shortAnswer(e.answer).join(" ")
      : null;
  return text ? text.slice(0, HISTORY_REPLY) : null;
}

function historyOf(entries: Entry[]): ChatTurn[] {
  const turns: ChatTurn[] = [];
  for (const e of entries) {
    const reply = shownText(e);
    if (reply != null) turns.push({ user: e.text.slice(0, MAX_MESSAGE), reply });
  }
  return turns.slice(-HISTORY_TURNS);
}

export default function ChatPanel({
  drawingId,
  plan,
  canAccept,
  name,
  open,
  top = 0,
  onOpen,
  onClose,
  onHighlight,
  onAccepted,
  onStale,
}: {
  drawingId: string;
  /** The version on screen: every message is about it. */
  plan: ProcessPlan;
  /** The version on screen may be changed (a draft, or the latest approved version with no draft). */
  canAccept: boolean;
  name: string;
  open: boolean;
  /** Where the open panel starts, in px from the top of the window. */
  top?: number;
  onOpen: () => void;
  onClose: () => void;
  /** The steps the latest current proposal would change (empty: none, or the panel is folded). */
  onHighlight: (stepKeys: string[]) => void;
  onAccepted: (result: ChatAccepted, editedBy: string) => void;
  /** The plan changed under the page: reload it. */
  onStale: () => void;
}) {
  const [entries, setEntries] = useState<Entry[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [accepting, setAccepting] = useState<Entry | null>(null);
  const nextId = useRef(1);
  const history = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  const update = (id: number, patch: Partial<Entry>) =>
    setEntries((list) => list.map((e) => (e.id === id ? { ...e, ...patch } : e)));

  /** An answer from a newer revision of the version on screen: the page is behind, reload it
   * (its proposal can then be accepted). */
  const catchUp = useCallback(
    (answer?: ChatAnswer | null) => {
      if (answer && answer.version === plan.version && answer.revision > plan.revision) onStale();
    },
    [plan, onStale],
  );

  async function send() {
    const text = message.trim();
    if (!text || busy) return;
    const id = nextId.current++;
    const earlier = historyOf(entries);
    setBusy(true);
    setMessage("");
    setEntries((list) => [...list, { id, text, pending: true }]);
    try {
      const r = await converseChat(drawingId, plan.version, text, earlier);
      update(id, { pending: false, result: r, ask: r.ask ?? undefined, answer: r.answer ?? undefined });
      catchUp(r.answer);
    } catch (e) {
      update(id, { problem: plainError(e), pending: false });
    } finally {
      setBusy(false);
      box.current?.focus();
    }
  }

  /** The proposal's question again (no model call), for the version on screen. */
  async function askAgain(entry: Entry) {
    if (!entry.ask || busy) return;
    const id = nextId.current++;
    setBusy(true);
    setEntries((list) => [...list, { id, text: entry.text, againOf: true, pending: true }]);
    const ask = { ...entry.ask, version: plan.version };
    try {
      const answer = await askChat(drawingId, ask);
      update(id, { ask, answer, pending: false });
      catchUp(answer);
    } catch (e) {
      update(id, { problem: plainError(e), pending: false });
    } finally {
      setBusy(false);
    }
  }

  // keep the latest message in view
  useEffect(() => {
    const el = history.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [entries, open]);

  const current = (e: Entry) =>
    !!e.answer?.proposal &&
    e.answer.version === plan.version &&
    e.answer.revision === plan.revision &&
    !e.saved &&
    !e.refused;

  // the steps of the latest current proposal, highlighted in the step table while the panel is open
  const shownKey = open
    ? ([...entries].reverse().find(current)?.answer?.proposal?.rows.map((r) => r.step_key) ?? []).join(",")
    : "";
  useEffect(() => {
    onHighlight(shownKey ? shownKey.split(",") : []);
  }, [shownKey, onHighlight]);

  async function accept(entry: Entry, editedBy: string) {
    const proposal = entry.answer?.proposal;
    if (!proposal || !entry.ask) return;
    setBusy(true);
    try {
      const result = await acceptChat(drawingId, entry.ask, proposal, editedBy || undefined, entry.text);
      const n = result.edits_applied;
      const where =
        result.plan.version !== proposal.version
          ? `in new draft v${result.plan.version} (v${proposal.version} is unchanged)`
          : `in draft v${result.plan.version}`;
      update(entry.id, { saved: `Saved: ${n} tool change${n === 1 ? "" : "s"} ${where}.` });
      onAccepted(result, editedBy);
    } catch (e) {
      if (e instanceof ApiError && (e.code === "PROPOSAL_CHANGED" || e.code === "STALE_REVISION")) {
        update(entry.id, { refused: true });
        onStale();
      } else update(entry.id, { problem: plainError(e) });
    } finally {
      setBusy(false);
      setAccepting(null);
    }
  }

  if (!open) {
    return (
      <button type="button" className={chat.openButton} onClick={onOpen} aria-label="Open the plan assistant" title="Plan assistant">
        <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M4 5h16v11H9l-5 4z" />
          <path d="M8 9.5h8M8 12.5h5" />
        </svg>
      </button>
    );
  }

  const nos = plan.plan.steps.map((s) => s.step_no);
  const a = nos[Math.min(2, nos.length - 1)];
  const b = nos[Math.min(7, nos.length - 1)];
  return (
    <aside className={chat.panel} style={{ top }} aria-label="Plan assistant">
      <div className={chat.head}>
        <div>
          <div className={chat.title}>Plan assistant · v{plan.version}</div>
          <div className={chat.sub}>Nothing is changed until you accept a proposal.</div>
        </div>
        <button type="button" className={chat.button} onClick={onClose} title="Fold the chat away (the messages are kept)">
          Close
        </button>
      </div>

      <div ref={history} className={chat.history}>
        {entries.length === 0 && (
          <p className={chat.empty}>
            Try: &quot;which tool is used in step {a ?? 10}?&quot;
            {b != null && b !== a ? <>, &quot;what else could step {b} use?&quot;</> : null} or &quot;can we avoid
            outsourcing?&quot;
          </p>
        )}
        {entries.map((e) => (
          <Exchange
            key={e.id}
            entry={e}
            plan={plan}
            busy={busy}
            canAccept={canAccept}
            current={current(e)}
            onAccept={() => setAccepting(e)}
            onAskAgain={() => askAgain(e)}
          />
        ))}
      </div>

      <form
        className={chat.foot}
        onSubmit={(ev) => {
          ev.preventDefault();
          send();
        }}
      >
        <textarea
          ref={box}
          className={chat.input}
          rows={2}
          value={message}
          maxLength={MAX_MESSAGE}
          disabled={busy}
          onChange={(ev) => setMessage(ev.target.value)}
          onKeyDown={(ev) => {
            if (ev.key === "Enter" && !ev.shiftKey) {
              ev.preventDefault();
              send();
            }
          }}
          placeholder="Ask about this plan…"
          aria-label="Your message"
        />
        <div className="flex items-center justify-between">
          <span className={chat.note}>
            {message.length}/{MAX_MESSAGE}
          </span>
          <button type="submit" className={chat.primary} disabled={busy || !message.trim()}>
            {busy ? "…" : "Send"}
          </button>
        </div>
      </form>

      {accepting?.answer?.proposal && (
        <AcceptDialog
          proposal={accepting.answer.proposal}
          name={name}
          busy={busy}
          onCancel={() => setAccepting(null)}
          onAccept={(who) => accept(accepting, who)}
        />
      )}
    </aside>
  );
}

function Exchange({
  entry: e,
  plan,
  busy,
  canAccept,
  current,
  onAccept,
  onAskAgain,
}: {
  entry: Entry;
  plan: ProcessPlan;
  busy: boolean;
  canAccept: boolean;
  current: boolean;
  onAccept: () => void;
  onAskAgain: () => void;
}) {
  const [details, setDetails] = useState(false);
  const r = e.result;
  const a = e.answer;
  const p = a?.proposal;
  const looked = r?.looked_up ?? [];
  const hasDetails = (r?.facts?.length ?? 0) > 0 || !!a || !!e.problem?.detail;
  return (
    <div className="space-y-2">
      <div className={chat.mine}>
        {e.againOf && <span className={chat.note}>Asked again: </span>}
        {e.text}
      </div>
      <div className={chat.theirs}>
        {looked.length > 0 && <div className={chat.reading}>Looked up: {looked.join(" · ")}</div>}
        {e.pending && <div className={chat.note}>Thinking…</div>}
        {e.problem && <p>{e.problem.text}</p>}
        {r &&
          (r.reply ? (
            <>
              <div className={chat.label}>AI summary</div>
              <p className="whitespace-pre-line">{r.reply}</p>
            </>
          ) : (
            <div className="space-y-0.5">
              {r.note && <p>{r.note}</p>}
              {(r.short ?? []).map((line, i) => (
                <p key={i}>{line}</p>
              ))}
            </div>
          ))}
        {/* written by code, not the model: proposals and complete lists */}
        {r && (r.code_lines ?? []).length > 0 && (
          <div className="space-y-0.5">
            {(r.code_lines ?? []).map((line, i) => (
              <p key={i}>{line}</p>
            ))}
          </div>
        )}
        {!r && a && (
          <div className="space-y-0.5">
            {shortAnswer(a).map((line, i) => (
              <p key={i}>{line}</p>
            ))}
          </div>
        )}

        {p && (
          <div className="space-y-1">
            <div className={chat.label}>
              Proposal · {p.rows.length} step{p.rows.length === 1 ? "" : "s"}
              {p.creates_version != null ? ` · accepting creates draft v${p.creates_version}` : ""}
            </div>
            <ProposalTable rows={p.rows} />
            {e.saved ? (
              <div className={chat.okNote}>{e.saved}</div>
            ) : e.refused ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className={chat.warnNote}>
                  The plan or the shop changed since this proposal was made, so nothing was saved. Ask again for a new
                  proposal.
                </span>
                <button type="button" className={chat.button} disabled={busy} onClick={onAskAgain}>
                  Ask again
                </button>
              </div>
            ) : !current ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className={chat.note}>
                  {a!.version === plan.version
                    ? "The plan has changed since this answer."
                    : `This answer is about v${a!.version}; v${plan.version} is on screen.`}
                </span>
                <button type="button" className={chat.button} disabled={busy} onClick={onAskAgain}>
                  Ask again
                </button>
              </div>
            ) : canAccept ? (
              <button type="button" className={chat.primary} disabled={busy} onClick={onAccept}>
                Accept…
              </button>
            ) : (
              <div className={chat.note}>This version is read-only: open the latest version to accept a proposal.</div>
            )}
          </div>
        )}

        {hasDetails && (
          <button type="button" className={chat.link} onClick={() => setDetails((d) => !d)} aria-expanded={details}>
            {details ? "Hide details" : "Show details"}
          </button>
        )}
        {details && <Details result={r} answer={a} />}
        {details && e.problem?.detail && <p className={chat.details}>{e.problem.detail}</p>}
      </div>
    </div>
  );
}

/** Every fact looked up for the message (or the code's answer asked again), the steps a
 * proposal leaves unchanged and what cannot be answered. */
function Details({ result: r, answer: a }: { result?: ChatConversed; answer?: ChatAnswer }) {
  const facts = r ? (r.facts ?? []) : (a?.answer ?? []);
  const notes = a?.step_notes ?? [];
  const cannot = (a?.cannot_answer ?? []).filter((t) => !facts.includes(t));
  if (facts.length + notes.length + cannot.length === 0) return null;
  return (
    <div className={chat.details}>
      <div className={chat.label}>What was looked up in the plan data</div>
      <ul className={chat.detailsList}>
        {facts.map((line, i) => (
          <li key={i} className="whitespace-pre-line">
            {line}
          </li>
        ))}
        {notes
          .filter((n) => !facts.includes(`Step ${n.step_no}: ${n.text}`))
          .map((n) => (
            <li key={n.step_key}>
              Step {n.step_no}: {n.text}
            </li>
          ))}
        {cannot.map((t, i) => (
          <li key={`c${i}`}>{t}</li>
        ))}
      </ul>
    </div>
  );
}
