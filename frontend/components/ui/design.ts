/**
 * Class names of the Figma design's building blocks (docs/design/figma-design-notes.md), for
 * the pages already moved to the dark design. Hover: 0.2 s ease out, as the design.
 */

const focus =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light";

export const ui = {
  /** Page background and text, with the design's dissolve when the page opens. */
  page: "dark-page min-h-[calc(var(--full-h)-var(--app-header-h))] bg-canvas font-sans text-ink animate-fade-in",
  /** Content area: 32 px sides, 28 px top and bottom, 20 px between blocks. */
  content: "mx-auto w-full max-w-[1440px] space-y-5 px-8 py-7",
  title: "font-display text-[30px] font-bold leading-tight text-ink",
  subtitle: "text-sm text-muted",

  /** Button/Action Primary: red; hover light red with dark text. */
  primary: `inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg bg-accent px-5 py-3 text-sm font-semibold text-ink transition-colors duration-200 ease-out hover:bg-accent-light hover:text-canvas disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-accent disabled:hover:text-ink ${focus}`,
  /** Button/Action Secondary: surface with a border; hover red border. */
  secondary: `inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg border border-line bg-surface px-5 py-3 text-sm font-semibold text-ink transition-colors duration-200 ease-out hover:border-accent disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:border-line ${focus}`,
  /** A smaller secondary button, for controls inside tables and panels (not in the design). */
  small: `inline-flex items-center justify-center whitespace-nowrap rounded-md border border-line bg-surface px-2 py-1 text-xs font-medium text-ink transition-colors duration-200 ease-out hover:border-accent disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:border-line ${focus}`,
  smallPrimary: `inline-flex items-center justify-center whitespace-nowrap rounded-md bg-accent px-3 py-1 text-xs font-semibold text-ink transition-colors duration-200 ease-out hover:bg-accent-light hover:text-canvas disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-accent disabled:hover:text-ink ${focus}`,
  link: `text-accent-light underline-offset-2 transition-colors duration-200 ease-out hover:underline ${focus}`,
  /** The next-step button in a list row (Figma "Button / Next step", in a table row): red outline; hover red. */
  outline: `group inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg border border-accent px-3.5 py-2 text-[13px] font-semibold text-ink transition-colors duration-200 ease-out hover:bg-accent ${focus}`,
  /** A quiet grey link beside a row's next-step button ("Open"). */
  quiet: `whitespace-nowrap rounded text-sm font-semibold text-muted transition-colors duration-200 ease-out hover:text-ink ${focus}`,

  /** Input field box (the design's: canvas background, border, radius 8). */
  input: `rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink placeholder:text-muted disabled:opacity-50 ${focus}`,
  inputSmall: `rounded-md border border-line bg-canvas px-2 py-1 text-xs text-ink placeholder:text-muted disabled:opacity-50 ${focus}`,
  label: "text-[13px] font-medium text-muted",

  /** Card: surface, border, radius 12. */
  card: "rounded-xl border border-line bg-surface",
  cardHead: "flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3",
  cardTitle: "text-[15px] font-semibold text-ink",

  /** Dialog over the page. */
  overlay: "fixed inset-0 !mt-0 z-50 flex items-center justify-center bg-black/60 p-4 animate-fade-in",
  dialog: "flex max-h-[calc(var(--full-h)*0.9)] w-full max-w-3xl flex-col gap-4 rounded-2xl border border-line bg-surface p-6 text-ink shadow-2xl",
  dialogTitle: "font-display text-2xl font-bold text-ink",

  checkbox: "mt-0.5 h-4 w-4 shrink-0 accent-accent",

  /** Tables inside a card (the design's "Tools table"): 11 px header row, 13 px rows. */
  table: "w-full text-left text-[13px] text-ink",
  thead: "border-b border-line text-[11px] text-muted",
  th: "px-4 py-2 font-semibold",
  row: "border-b border-line last:border-b-0 transition-colors duration-200 ease-out hover:bg-white/[0.02]",
  td: "px-4 py-[11px]",
  /** List tables (the design's "Drawings table" on Project · drawings): 12 px header, 14 px rows. */
  listTh: "px-5 py-2.5 text-xs font-semibold text-muted",
  listTd: "px-5 py-3.5",
  /** Outlined status pill of that table; add a border and text colour. */
  pill: "inline-block whitespace-nowrap rounded-full border px-2.5 py-1 text-xs font-semibold",
  /** The table's "Next step" link: light red, semibold. */
  nextStep: `whitespace-nowrap rounded text-sm font-semibold text-accent-light transition-colors duration-200 ease-out hover:text-ink ${focus}`,
  /** A link-style action in a card heading (the design's "+ Add tools from the catalogue"). */
  headAction: `rounded text-[13px] font-semibold text-ink transition-colors duration-200 ease-out hover:text-accent-light ${focus}`,
  /** Filter chips (Verified drawings); the chosen one is red like the design's tabs. */
  chip: `rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors duration-200 ease-out ${focus}`,
  chipOn: "border-accent bg-accent text-ink",
  chipOff: "border-line text-ink hover:border-accent",
};
