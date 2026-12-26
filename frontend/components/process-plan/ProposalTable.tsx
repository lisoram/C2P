"use client";

/**
 * A chat proposal's rows, as the backend built them (nothing is worked out here): the step, the
 * tool now and the proposed one (with their holders), the status now and after accepting, and
 * every warning the change would raise. Used in the chat panel and in the accept dialog.
 */

import type { ProposalRow } from "@/lib/api/processPlan";

import { chat } from "./chatStyle";

const STATUS_WORDS: Record<string, string> = {
  ready: "ready",
  waiting: "waiting",
  outsource: "outsource",
  needs_review: "needs review",
};

function status(s: string | null | undefined): string {
  return s ? (STATUS_WORDS[s] ?? s) : "–";
}

function Tool({ code, name, partner }: { code?: string | null; name?: string | null; partner?: string | null }) {
  if (!code) return <>–</>;
  return (
    <>
      <div className={chat.code}>{code}</div>
      {name && <div className={chat.toolName}>{name}</div>}
      {partner && <div className={`${chat.code} ${chat.toolName}`}>+ {partner}</div>}
    </>
  );
}

export default function ProposalTable({ rows }: { rows: ProposalRow[] }) {
  return (
    <div className={chat.tableWrap}>
      <table className={chat.table}>
        <thead>
          <tr>
            <th className={chat.th}>Step</th>
            <th className={chat.th}>Tool now</th>
            <th className={chat.th}>Proposed tool</th>
            <th className={chat.th}>Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.step_key}>
              <td className={chat.td}>
                <div className="font-medium">{r.step_no}</div>
                <div>{r.operation_name}</div>
                {r.feature_label && <div className={chat.toolName}>{r.feature_label}</div>}
              </td>
              <td className={chat.td}>
                <Tool code={r.old_tool} name={r.old_tool_name} partner={r.old_partner} />
              </td>
              <td className={chat.td}>
                <Tool code={r.new_tool} name={r.new_tool_name} partner={r.new_partner} />
                {(r.warnings ?? []).map((w) => (
                  <div key={w} className={`mt-0.5 ${chat.warning}`}>
                    ⚠ {w}
                  </div>
                ))}
              </td>
              <td className={`${chat.td} whitespace-nowrap`}>
                <div>now: {status(r.old_status)}</div>
                <div>after: {status(r.new_status)}</div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
