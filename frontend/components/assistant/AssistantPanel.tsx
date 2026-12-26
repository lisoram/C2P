"use client";

/**
 * The drawing assistant: a small icon at the bottom right, which opens a large panel down
 * the right side. The user only types. The backend looks up every fact and checks the reply;
 * a proposed change is listed by code with old and new values, and nothing is saved until
 * Accept. Ignore leaves the data as it is.
 *
 * The panel stays mounted while folded away, so the chat is kept while the page is open.
 */

import { useEffect, useRef, useState } from "react";

import { ui } from "@/components/ui/design";
import type { AssistantProposal, AssistantReply, AssistantTurn } from "@/lib/api/assistant";
import { ApiError } from "@/lib/api/request";

const MAX_MESSAGE = 2000; // AssistantRequest.message
const HISTORY_TURNS = 6;
const HISTORY_REPLY = 1500; // AssistantTurn.reply

/** The panel's width, and the same room kept free in the page beside it on wide screens. */
export const ASSISTANT_WIDTH = "xl:w-[min(37.5rem,calc(45vw/var(--ui-scale)))]";
export const ASSISTANT_ROOM = "xl:pr-[min(37.5rem,calc(45vw/var(--ui-scale)))]";

type Proposed<R extends AssistantReply> = NonNullable<R["proposal"]>;

type Entry<R extends AssistantReply = AssistantReply> = {
  id: number;
  text: string;
  reply?: R;
  problem?: string;
  decided?: "saved" | "ignored" | "failed";
};

function plainError(e: unknown): string {
  if (!(e instanceof ApiError)) return "Something went wrong. Nothing was changed. Please try again.";
  if (e.status === 0) return "I can't reach the server just now. Check that it is running, then try again.";
  if (e.code === "STALE_REVISION") return "The data changed in the meantime. Reload the page and ask again.";
  return `${e.message} (${e.code})`;
}

/** What the screen showed for an exchange, sent with the next message. */
function historyOf(entries: Entry[]): AssistantTurn[] {
  const turns: AssistantTurn[] = [];
  for (const { text, reply } of entries) {
    if (!reply) continue;
    const shown = [reply.reply ?? [reply.note, ...(reply.short ?? [])].join(" "), ...(reply.code_lines ?? [])]
      .filter(Boolean)
      .join(" ");
    turns.push({ user: text, reply: shown.slice(0, HISTORY_REPLY) });
  }
  return turns.slice(-HISTORY_TURNS);
}

interface Props<R extends AssistantReply> {
  title: string;
  /** A line under the title, e.g. which data the answers are about. */
  about: string;
  open: boolean;
  onOpen: () => void;
  onClose: () => void;
  /** The revision on screen: a proposal made on another one can't be accepted. */
  revision: number;
  /** The version on screen, where the data has versions (the part model). */
  version?: number;
  send: (message: string, history: AssistantTurn[]) => Promise<R>;
  /** Saves the proposal. false: it could not be saved (the page says why). */
  onAccept: (proposal: Proposed<R>) => Promise<boolean>;
  /** The rows the latest open proposal would change (empty: none). */
  onHighlight: (keys: string[]) => void;
}

export default function AssistantPanel<R extends AssistantReply = AssistantReply>({
  title,
  about,
  open,
  onOpen,
  onClose,
  revision,
  version,
  send,
  onAccept,
  onHighlight,
}: Props<R>) {
  const [entries, setEntries] = useState<Entry<R>[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const nextId = useRef(1);
  const list = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);

  const update = (id: number, patch: Partial<Entry<R>>) =>
    setEntries((all) => all.map((e) => (e.id === id ? { ...e, ...patch } : e)));

  const isOpen = (e: Entry<R>) => {
    const p = e.reply?.proposal as (AssistantProposal & { version?: number }) | null | undefined;
    return !!p && !e.decided && p.based_on_revision === revision && p.version === version;
  };

  useEffect(() => {
    if (open) box.current?.focus();
    else if (wasOpen.current) opener.current?.focus();
    wasOpen.current = open;
  }, [open]);

  useEffect(() => {
    const el = list.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [entries, open]);

  const marked = open
    ? ([...entries].reverse().find(isOpen)?.reply?.proposal?.changes.map((c) => c.key ?? "") ?? []).join(",")
    : "";
  useEffect(() => {
    onHighlight(marked ? marked.split(",").filter(Boolean) : []);
  }, [marked, onHighlight]);

  async function submit() {
    const message = text.trim();
    if (!message || busy) return;
    const id = nextId.current++;
    const history = historyOf(entries);
    setText("");
    setBusy(true);
    setEntries((all) => [...all, { id, text: message }]);
    try {
      update(id, { reply: await send(message, history) });
    } catch (e) {
      update(id, { problem: plainError(e) });
    } finally {
      setBusy(false);
    }
  }

  async function accept(entry: Entry<R>) {
    const proposal = entry.reply?.proposal as Proposed<R> | null | undefined;
    if (!proposal || busy) return;
    setBusy(true);
    try {
      update(entry.id, { decided: (await onAccept(proposal)) ? "saved" : "failed" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {!open && (
        <button
          ref={opener}
          type="button"
          onClick={onOpen}
          aria-label="Open the assistant"
          title="Assistant"
          className="fixed bottom-5 right-5 z-30 flex h-12 w-12 items-center justify-center rounded-full border border-line bg-surface text-ink shadow-lg shadow-black/40 transition-colors duration-200 ease-out hover:border-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light animate-fade-in"
        >
          <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M4 5h16v11H9l-5 4z" />
            <path d="M8 9.5h8M8 12.5h5" />
          </svg>
        </button>
      )}
      <aside
        aria-label={title}
        onKeyDown={(e) => e.key === "Escape" && onClose()}
        className={`fixed bottom-0 right-0 top-[var(--app-header-h)] z-30 w-full flex-col border-l border-line bg-surface text-ink shadow-2xl shadow-black/50 animate-panel-in sm:w-[37.5rem] ${ASSISTANT_WIDTH} ${open ? "flex" : "hidden"}`}
      >
        <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
          <div>
            <h2 className={ui.cardTitle}>{title}</h2>
            <p className="text-xs text-muted">{about}</p>
          </div>
          <button type="button" onClick={onClose} title="Close (Escape); the chat is kept" className={ui.small}>
            Close
          </button>
        </div>

        <div ref={list} className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4 text-sm" aria-live="polite">
          {entries.length === 0 && (
            <p className="text-muted">Ask in your own words. Nothing is changed until you accept a proposal.</p>
          )}
          {entries.map((e) => (
            <div key={e.id} className="space-y-2">
              <div className="ml-auto w-fit max-w-[85%] whitespace-pre-line rounded-lg bg-line px-3 py-2">{e.text}</div>
              <div className="max-w-[95%] space-y-2 rounded-lg border border-line bg-canvas px-3 py-2 leading-relaxed">
                {!e.reply && !e.problem && <p className="text-muted">Looking it up…</p>}
                {e.problem && <p className="text-error">{e.problem}</p>}
                {e.reply && <Answer reply={e.reply} />}
                {e.reply?.proposal && (
                  <div className="space-y-2 rounded-md border border-line bg-surface p-3">
                    <table className="w-full text-left text-xs">
                      <thead className="text-[11px] text-muted">
                        <tr>
                          <th className="py-1 pr-2 font-semibold">Change</th>
                          <th className="py-1 pr-2 font-semibold">Now</th>
                          <th className="py-1 font-semibold">Proposed</th>
                        </tr>
                      </thead>
                      <tbody>
                        {e.reply.proposal.changes.map((c, i) => (
                          <tr key={i} className="border-t border-line align-top">
                            <td className="py-1.5 pr-2 font-mono">{c.label}</td>
                            <td className="py-1.5 pr-2 text-muted">{c.before ?? "nothing"}</td>
                            <td className="py-1.5 font-medium">{c.after ?? "removed"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {(e.reply.code_lines ?? []).map((line) => (
                      <p key={line} className="text-xs text-muted">{line}</p>
                    ))}
                    {isOpen(e) && (
                      <div className="flex gap-2">
                        <button type="button" onClick={() => accept(e)} disabled={busy} className={ui.smallPrimary}>
                          Accept
                        </button>
                        <button type="button" onClick={() => update(e.id, { decided: "ignored" })} className={ui.small}>
                          Ignore
                        </button>
                      </div>
                    )}
                    {e.decided === "saved" && <p className="text-xs text-ok">✓ Saved</p>}
                    {e.decided === "ignored" && <p className="text-xs text-muted">Ignored: nothing changed.</p>}
                    {e.decided === "failed" && (
                      <p className="text-xs text-caution">⚠ Not saved. The page says why; ask again.</p>
                    )}
                    {!e.decided && !isOpen(e) && (
                      <p className="text-xs text-caution">⚠ The data has changed since this proposal. Ask again.</p>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>

        <form
          className="space-y-1.5 border-t border-line px-4 py-3"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <textarea
            ref={box}
            rows={3}
            value={text}
            maxLength={MAX_MESSAGE}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                submit();
              }
            }}
            aria-label="Your message"
            placeholder="Type your question or change…"
            className={`w-full resize-none ${ui.input}`}
          />
          <div className="flex items-center justify-between">
            <span className="text-xs text-muted">
              {text.length}/{MAX_MESSAGE}
            </span>
            <button type="submit" disabled={busy || !text.trim()} className={ui.smallPrimary}>
              {busy ? "…" : "Send"}
            </button>
          </div>
        </form>
      </aside>
    </>
  );
}

/** The checked reply; without one, why, and the facts looked up. */
function Answer({ reply }: { reply: AssistantReply & { warning?: string | null } }) {
  return (
    <>
      {!!reply.looked_up?.length && <p className="text-xs text-muted">Looked up: {reply.looked_up.join(" · ")}</p>}
      {reply.reply && <p>{reply.reply}</p>}
      {reply.warning && <p className="text-caution">⚠ {reply.warning}</p>}
      {reply.note && <p className="text-xs text-caution">⚠ {reply.note}</p>}
      {!!reply.short?.length && (
        <ul className="list-disc space-y-0.5 pl-4 text-xs">
          {reply.short.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      {!!reply.facts?.length && (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer">Show details</summary>
          <ul className="mt-1 list-disc space-y-0.5 pl-4">
            {reply.facts.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}
