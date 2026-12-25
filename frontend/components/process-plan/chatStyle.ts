/**
 * Every class name the plan chat uses (ChatPanel, ProposalTable, AcceptDialog), in one place.
 * The chat is not in the Figma design: it keeps its layout, with the design's colours and
 * fonts (docs/design/figma-design-notes.md).
 */

import { ui } from "@/components/ui/design";

/** Width of the open panel; the page keeps this much room for it on wide screens (page.tsx). */
export const CHAT_WIDTH = "sm:w-[440px]";

export const chat = {
  // folded away: a small round assistant icon at the bottom right
  openButton:
    "fixed bottom-5 right-5 z-30 flex h-12 w-12 items-center justify-center rounded-full border border-line bg-surface text-ink shadow-lg shadow-black/40 transition-colors duration-200 ease-out hover:border-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light animate-fade-in",

  // open: a panel down the right side, starting below the page's title row so it never covers
  // the Approve button (its top is set by page.tsx)
  panel: `fixed bottom-0 right-0 z-40 flex w-full flex-col border-l border-t border-line bg-surface text-ink shadow-2xl shadow-black/50 animate-panel-in ${CHAT_WIDTH}`,
  head: "flex items-center justify-between gap-2 border-b border-line px-4 py-3",
  title: "text-[15px] font-semibold text-ink",
  sub: "text-xs text-muted",
  history: "min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4",
  empty: "text-sm text-muted",
  foot: "space-y-1.5 border-t border-line px-4 py-3",

  // one exchange: the message (right) and the answer (left)
  mine: "ml-auto w-fit max-w-[85%] whitespace-pre-line rounded-lg bg-line px-3 py-2 text-sm text-ink",
  theirs: "max-w-[95%] space-y-2 rounded-lg border border-line bg-canvas px-3 py-2 text-sm leading-relaxed text-ink",
  reading: "text-xs text-muted",
  note: "text-xs text-muted",
  warnNote: "text-xs text-caution",
  okNote: "text-xs text-ok",
  label: "text-[11px] font-semibold uppercase tracking-wide text-muted",
  link: "text-xs text-muted underline transition-colors duration-200 ease-out hover:text-ink",
  details: "rounded-md border border-line bg-surface p-2 text-xs text-muted",
  detailsList: "mt-1 list-disc space-y-0.5 pl-4",

  // controls
  button: ui.small,
  primary: ui.smallPrimary,
  input: `w-full resize-none ${ui.input}`,

  // the proposal table
  tableWrap: "overflow-x-auto rounded-md border border-line",
  table: "w-full text-left text-xs",
  th: "border-b border-line px-2 py-1.5 text-[11px] font-semibold text-muted",
  td: "border-t border-line px-2 py-1.5 align-top",
  code: "font-mono",
  toolName: "text-muted",
  warning: "text-caution",

  // the accept dialog
  overlay: ui.overlay,
  dialog: ui.dialog,
  dialogTitle: ui.dialogTitle,
  dialogText: "text-sm text-muted",
  nameInput: `w-48 ${ui.input}`,
};

/** Step table marks while the chat is open (StepTable): a row a shown proposal would change,
 * and a row a proposal accepted from the chat changed. */
export const rowMark = {
  proposed: "bg-info/[0.08] outline outline-2 -outline-offset-2 outline-info/70",
  proposedTag: "mt-0.5 whitespace-nowrap text-[11px] font-semibold text-info",
  changed: "bg-ok/[0.07]",
  changedTag: "mt-0.5 whitespace-nowrap text-[11px] font-semibold text-ok",
};
