"use client";

/**
 * The next-step button (Figma file w3E3jIbSWecKSGeNuvM0Rw, page "Next step buttons"): a normal
 * link with the label and an arrow to the right, at the far right of a page's title row once the
 * page's step is done. Nothing opens by itself. Step names and links come from shell/steps.ts.
 *
 * When the user's own action on the page has just finished the step (`announce`), screen readers
 * are told once: keyboard focus that was lost (the focused "Confirm" button or the dialog went
 * away) moves to the link, which is then read out; otherwise a polite status line says it. That
 * status line is in the page before the link appears (a page that announces renders NextStep
 * all the time, with `shown` false until the step is done), so screen readers catch the change.
 * Present when the page opens, it takes no focus and says nothing.
 *
 * It follows the step lock (shell/stepRules.ts): while the step's facts load it is not shown;
 * locked, it shows disabled with the padlock and the reason. Nothing opens by itself.
 */

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { LockIcon, useStepOpen } from "@/components/shell/StepLock";
import { STEPS, type StepKey } from "@/components/shell/steps";

import { ui } from "./design";
import { ArrowRightIcon } from "./icons";

type Target = { step: StepKey; drawingId: string; href?: never; label?: never } | { href: string; label: string; step?: never; drawingId?: never };

type Props = Target & {
  /** primary (red) on a workflow page; secondary when the work is finished; row in a list. */
  variant?: "primary" | "secondary" | "row";
  /** False: only the (empty) status line is rendered, ready for when the step is done. */
  shown?: boolean;
  /** True when the user's own action on this page has just finished the step. */
  announce?: boolean;
  /** Words for screen readers only, after the label (e.g. the file name in a list row). */
  context?: string;
};

const LOOK = { primary: ui.primary, secondary: ui.secondary, row: ui.outline };

export default function NextStep({ step, drawingId, href, label, variant = "primary", shown: done = true, announce, context }: Props) {
  const s = step ? STEPS.find((x) => x.key === step) : undefined;
  const to = s && drawingId !== undefined ? s.forDrawing(encodeURIComponent(drawingId)) : (href ?? "");
  const text = s ? `Go to ${s.name.toLowerCase()}` : (label ?? "");
  const lock = useStepOpen(step ?? "upload", drawingId);
  const shown = done && !!lock?.open;
  const link = useRef<HTMLAnchorElement>(null);
  const [said, setSaid] = useState("");

  useEffect(() => {
    if (!announce || !shown) {
      setSaid(""); // ready to be said again next time
      return;
    }
    const active = document.activeElement;
    if (!active || active === document.body) {
      link.current?.focus();
      return;
    }
    const t = setTimeout(() => setSaid(`Next step ready: ${text}.`), 150);
    return () => clearTimeout(t);
  }, [announce, shown, text]);

  return (
    <>
      {shown && (
        <Link
          ref={link}
          href={to}
          title={text.length > 40 ? text : undefined}
          className={`${LOOK[variant]} min-w-0 max-w-full`}
        >
          <span className="min-w-0 truncate">
            {text}
            {context && <span className="sr-only">: {context}</span>}
          </span>
          <ArrowRightIcon className={variant === "row" ? "text-accent-light group-hover:text-ink" : ""} />
        </Link>
      )}
      {done && lock && !lock.open && (
        <span
          role="link"
          aria-disabled="true"
          tabIndex={0}
          title={lock.reason}
          className={`${LOOK[variant]} min-w-0 max-w-full cursor-not-allowed opacity-50`}
        >
          <LockIcon />
          <span className="min-w-0 truncate">
            {text}
            <span className="sr-only">, locked. {lock.reason}</span>
          </span>
        </span>
      )}
      {announce !== undefined && (
        <span role="status" className="sr-only">
          {said}
        </span>
      )}
    </>
  );
}
