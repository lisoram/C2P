/**
 * Small state icons (not in the Figma design), drawn at the text size. They go with a word
 * ("Needs review", "Warning", …) so a state is never shown by colour alone.
 */

type Props = { className?: string };

const base = {
  viewBox: "0 0 16 16",
  width: "1em",
  height: "1em",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.6,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  "aria-hidden": true,
};

/** Triangle with "!": warnings and "needs review". */
export function WarningIcon({ className = "" }: Props) {
  return (
    <svg {...base} className={`inline-block shrink-0 ${className}`}>
      <path d="M8 1.8 15 14H1z" />
      <path d="M8 6.2v3.6M8 11.9v.1" />
    </svg>
  );
}

/** Circle with "i": notices. */
export function InfoIcon({ className = "" }: Props) {
  return (
    <svg {...base} className={`inline-block shrink-0 ${className}`}>
      <circle cx="8" cy="8" r="6.6" />
      <path d="M8 7.2v4.2M8 4.8v.1" />
    </svg>
  );
}

/** Circle with a tick: done. */
export function OkIcon({ className = "" }: Props) {
  return (
    <svg {...base} className={`inline-block shrink-0 ${className}`}>
      <circle cx="8" cy="8" r="6.6" />
      <path d="m5.2 8.2 1.9 1.9 3.8-4" />
    </svg>
  );
}

/** Octagon with "×": something failed. */
export function ErrorIcon({ className = "" }: Props) {
  return (
    <svg {...base} className={`inline-block shrink-0 ${className}`}>
      <path d="M5.3 1.5h5.4l3.8 3.8v5.4l-3.8 3.8H5.3l-3.8-3.8V5.3z" />
      <path d="m6 6 4 4M10 6l-4 4" />
    </svg>
  );
}

/** A line arrow to the right: the next-step buttons (Figma "Button / Next step"). */
export function ArrowRightIcon({ className = "" }: Props) {
  return (
    <svg {...base} className={`inline-block shrink-0 ${className}`}>
      <path d="M2.5 8h11M9.5 4l4 4-4 4" />
    </svg>
  );
}

/** A screen with a small picture in its corner: the drawing's "Pop out" / "Put back" button. */
export function PictureInPictureIcon({ className = "" }: Props) {
  return (
    <svg {...base} className={`inline-block shrink-0 ${className}`}>
      <rect x="1.5" y="2.5" width="13" height="11" rx="1.5" />
      <rect x="8" y="8" width="4.5" height="3.5" rx="0.5" fill="currentColor" />
    </svg>
  );
}
