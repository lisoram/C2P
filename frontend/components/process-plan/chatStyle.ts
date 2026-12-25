/**
 * Every class name the plan chat uses (ChatPanel, ProposalTable, AcceptDialog), in one place,
 * so the chat can be restyled from the Figma design without touching its logic. Plain on
 * purpose: grey text, thin borders, no colour beyond what a state needs.
 */

export const chat = {
  // folded away: a small round assistant icon at the bottom right
  openButton:
    "fixed bottom-5 right-5 z-30 flex h-12 w-12 items-center justify-center rounded-full border border-slate-300 bg-white text-slate-700 shadow-md hover:bg-slate-50",

  // open: a panel down the right side; the page keeps room for it on wide screens (page.tsx)
  panel: "fixed inset-y-0 right-0 z-40 flex w-full flex-col border-l border-slate-300 bg-white shadow-xl sm:w-[480px]",
  head: "flex items-center justify-between gap-2 border-b border-slate-200 px-4 py-3",
  title: "text-sm font-semibold text-slate-900",
  sub: "text-xs text-slate-500",
  history: "min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4",
  empty: "text-sm text-slate-500",
  foot: "space-y-1 border-t border-slate-200 px-4 py-3",

  // one exchange: the message (right) and the answer (left)
  mine: "ml-auto w-fit max-w-[85%] whitespace-pre-line rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-900",
  theirs: "max-w-[95%] space-y-2 rounded-lg border border-slate-200 px-3 py-2 text-sm leading-relaxed text-slate-800",
  reading: "text-xs text-slate-500",
  note: "text-xs text-slate-500",
  warnNote: "text-xs text-amber-800",
  okNote: "text-xs text-green-800",
  label: "text-[11px] font-semibold uppercase tracking-wide text-slate-500",
  link: "text-xs text-slate-500 underline hover:text-slate-800",
  details: "rounded border border-slate-200 bg-slate-50 p-2 text-xs text-slate-600",
  detailsList: "mt-1 list-disc space-y-0.5 pl-4",

  // controls
  button:
    "rounded border border-slate-300 bg-white px-2 py-1 text-xs text-slate-800 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40",
  primary:
    "rounded border border-slate-800 bg-slate-800 px-3 py-1 text-xs font-medium text-white hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-40",
  input: "w-full resize-none rounded border border-slate-300 px-2 py-1.5 text-sm disabled:bg-slate-100",

  // the proposal table
  tableWrap: "overflow-x-auto rounded border border-slate-200",
  table: "w-full text-left text-xs",
  th: "bg-slate-100 px-1.5 py-1 font-medium text-slate-600",
  td: "border-t border-slate-200 px-1.5 py-1 align-top",
  code: "font-mono",
  toolName: "text-slate-500",
  warning: "text-amber-800",

  // the accept dialog
  overlay: "fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4",
  dialog: "flex max-h-[90vh] w-full max-w-3xl flex-col gap-3 rounded bg-white p-4 shadow-xl",
  dialogTitle: "text-base font-semibold text-slate-900",
  dialogText: "text-sm text-slate-700",
  nameInput: "w-48 rounded border border-slate-300 px-2 py-1 text-sm",
};

/** Step table marks while the chat is open (StepTable): a row a shown proposal would change,
 * and a row a proposal accepted from the chat changed. */
export const rowMark = {
  proposed: "bg-sky-50 outline outline-2 -outline-offset-2 outline-sky-400",
  proposedTag: "ml-1 whitespace-nowrap font-sans text-[11px] font-semibold text-sky-700",
  changed: "bg-green-50",
  changedTag: "ml-1 whitespace-nowrap font-sans text-[11px] font-semibold text-green-700",
};
