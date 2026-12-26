"use client";

/**
 * Ask the assistant for a change. It only proposes: nothing is written until
 * the reviewer accepts, which sends the proposed operations as a normal PATCH.
 */

import { useState } from "react";

import { ui } from "@/components/ui/design";
import { ApiError, askBot, type BotProposal, type ExtractionResult, type PatchOperation } from "@/lib/api";
import { hasIds, show, type Section } from "@/lib/fields";

type Message =
  | { kind: "user"; text: string }
  | { kind: "question"; text: string }
  | { kind: "error"; text: string }
  | { kind: "proposal"; proposal: BotProposal; base: ExtractionResult; state: "open" | "accepted" | "rejected" }
  | { kind: "info"; text: string };

interface Props {
  drawingId: string;
  revision: number;
  draft: ExtractionResult;
  readOnly: boolean;
  onAccept: (operations: PatchOperation[], basedOn: number) => Promise<boolean>;
  onHighlight: (keys: Set<string>) => void;
  /** An answer (or an error) arrived: the panel may be behind the drawing's tab. */
  onReply?: () => void;
}

/** "/dimensions/2/value" -> "dimensions d3 · value", using the draft the proposal was made on. */
export function describePath(path: string, draft: ExtractionResult): string {
  const [section, index, ...rest] = path.split("/").slice(1);
  const field = rest.join("/");
  if (index === "-") return `${section}: new item`;
  const items = (draft as unknown as Record<string, Record<string, unknown>[]>)[section] ?? [];
  const n = Number(index);
  const name = hasIds(section as Section) ? String(items[n]?.id ?? `#${n + 1}`) : `#${n + 1}`;
  return `${section} ${name}${field ? ` · ${field.replace(/_/g, " ")}` : " (whole item)"}`;
}

function highlightKeys(proposal: BotProposal): Set<string> {
  return new Set(
    proposal.operations
      .map((op) => op.path.split("/").slice(1, 3).join("/"))
      .filter((key) => !key.endsWith("/-")),
  );
}

export default function BotPanel({ drawingId, revision, draft, readOnly, onAccept, onHighlight, onReply }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  function update(i: number, state: "accepted" | "rejected") {
    setMessages((m) => m.map((msg, j) => (j === i && msg.kind === "proposal" ? { ...msg, state } : msg)));
    onHighlight(new Set());
  }

  async function send(e: React.FormEvent) {
    e.preventDefault();
    const instruction = text.trim();
    if (!instruction || busy) return;
    setText("");
    setBusy(true);
    setMessages((m) => [
      // An open proposal is outdated once a new instruction is sent
      ...m.map((msg) => (msg.kind === "proposal" && msg.state === "open" ? { ...msg, state: "rejected" as const } : msg)),
      { kind: "user", text: instruction },
    ]);
    onHighlight(new Set());
    try {
      const reply = await askBot(drawingId, instruction, revision);
      if (reply.status === "proposed") {
        const proposal = reply as BotProposal;
        // keep the draft it was made on, to name its paths
        setMessages((m) => [...m, { kind: "proposal", proposal, base: draft, state: "open" }]);
        onHighlight(highlightKeys(proposal));
      } else {
        setMessages((m) => [...m, { kind: "question", text: reply.question }]);
      }
    } catch (err) {
      const apiErr = err as ApiError;
      const text = apiErr.code === "AI_UNAVAILABLE"
        ? "The assistant is unavailable right now (Gemini busy or unreachable). Try again in a minute, or edit by hand."
        : `${apiErr.message} (${apiErr.code})`;
      setMessages((m) => [...m, { kind: "error", text }]);
    } finally {
      setBusy(false);
      onReply?.();
    }
  }

  async function accept(i: number, proposal: BotProposal) {
    const ok = await onAccept(proposal.operations, proposal.based_on_revision);
    if (ok) update(i, "accepted");
    else {
      update(i, "rejected");
      setMessages((m) => [...m, {
        kind: "info",
        text: "That proposal could not be applied (the draft may have changed). Ask again.",
      }]);
    }
  }

  return (
    <aside className={`flex flex-col ${ui.card} lg:max-h-[calc(100vh-7rem)]`}>
      <header className="border-b border-line px-[18px] py-3">
        <h2 className={ui.cardTitle}>Assistant</h2>
        <p className="text-xs text-muted">
          Describe a correction, e.g. &ldquo;d3 should be 35&rdquo; or &ldquo;material grade is C45&rdquo;.
          You review every change before it is applied.
        </p>
      </header>

      <div className="flex-1 space-y-3 overflow-y-auto p-4 text-sm">
        {messages.length === 0 && <p className="text-muted">No messages yet.</p>}
        {messages.map((msg, i) => {
          if (msg.kind === "user")
            return <div key={i} className="ml-8 rounded-[10px] bg-line px-3 py-[9px] text-[13px] text-ink">{msg.text}</div>;
          if (msg.kind === "question")
            return <div key={i} className="mr-8 rounded-[10px] border border-line bg-canvas px-3 py-[9px] text-[13px]">{msg.text}</div>;
          if (msg.kind === "error")
            return <div key={i} className="mr-8 rounded-[10px] border border-error/50 bg-error/[0.07] px-3 py-[9px] text-[13px] text-error">{msg.text}</div>;
          if (msg.kind === "info")
            return <div key={i} className="mr-8 rounded-[10px] border border-caution/50 bg-caution/[0.07] px-3 py-[9px] text-[13px] text-caution">{msg.text}</div>;
          const { proposal, base, state } = msg;
          return (
            <div key={i} className="space-y-2 rounded-[10px] border border-line p-[14px] animate-fade-in">
              <p className="text-[13px] font-semibold">Proposed change{proposal.changes.length > 1 ? "s" : ""}:</p>
              <ul className="space-y-1">
                {proposal.changes.map((c, j) => (
                  <li key={j} className="text-xs">
                    <span className="font-mono text-muted">{describePath(c.path, base)}</span>
                    <div>
                      {c.before !== null && c.before !== undefined && (
                        <span className="text-error line-through">{show(c.before)}</span>
                      )}
                      {c.before !== null && c.before !== undefined && c.after !== undefined && " → "}
                      {c.after !== undefined && c.after !== null
                        ? <span className="font-medium text-ok">{show(c.after)}</span>
                        : <span className="italic text-muted">removed</span>}
                    </div>
                  </li>
                ))}
              </ul>
              {state === "open" && !readOnly && (
                <div className="flex gap-2">
                  <button
                    onClick={() => accept(i, proposal)}
                    className={ui.primary}
                  >
                    Accept
                  </button>
                  <button onClick={() => update(i, "rejected")} className={ui.secondary}>
                    Reject
                  </button>
                </div>
              )}
              {state === "accepted" && <p className="text-xs text-ok">✓ Applied</p>}
              {state === "rejected" && <p className="text-xs text-muted">Not applied</p>}
            </div>
          );
        })}
        {busy && <p className="text-muted">Thinking…</p>}
      </div>

      {!readOnly && (
        <form onSubmit={send} className="flex gap-2 border-t border-line p-[14px]">
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={2000}
            placeholder="Describe a correction…"
            className={`min-w-0 flex-1 ${ui.input}`}
          />
          <button
            disabled={busy || !text.trim()}
            className={ui.secondary}
          >
            Send
          </button>
        </form>
      )}
    </aside>
  );
}
