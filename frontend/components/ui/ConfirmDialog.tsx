"use client";

/**
 * The app's "Are you sure?" dialog, instead of the browser's own confirm box.
 * `await askConfirm("Delete step 10? It cannot be undone.")` resolves true or false. The text up
 * to the first "?" is the title, the rest the explanation. The confirm button says the first
 * word of the question (Delete, Confirm, Discard…) unless `confirmLabel` is given.
 * ConfirmHost (mounted once in AppShell) shows it. Escape or a click outside cancels; the focus
 * starts on Cancel, stays in the dialog and goes back where it was.
 */

import { useEffect, useRef, useState } from "react";

import { ui } from "./design";

type Ask = { title: string; body: string; confirmLabel: string; resolve: (ok: boolean) => void };

let show: ((ask: Ask) => void) | null = null;

export function askConfirm(question: string, { confirmLabel }: { confirmLabel?: string } = {}): Promise<boolean> {
  if (!show) return Promise.resolve(window.confirm(question)); // no host on this page
  const cut = question.indexOf("?") + 1;
  const title = cut > 0 ? question.slice(0, cut) : question;
  const body = cut > 0 ? question.slice(cut).trim() : "";
  const word = title.split(/\s+/)[0].replace(/[^A-Za-z]/g, "");
  return new Promise((resolve) => show!({ title, body, confirmLabel: confirmLabel ?? (word || "OK"), resolve }));
}

export function ConfirmHost() {
  const [ask, setAsk] = useState<Ask | null>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const ok = useRef<HTMLButtonElement>(null);
  const before = useRef<Element | null>(null);

  useEffect(() => {
    show = (a) => {
      before.current = document.activeElement;
      setAsk(a);
    };
    return () => {
      show = null;
    };
  }, []);

  useEffect(() => {
    if (ask) cancel.current?.focus();
  }, [ask]);

  if (!ask) return null;

  function close(answer: boolean) {
    ask!.resolve(answer);
    setAsk(null);
    const back = before.current as HTMLElement | null;
    if (back && back.isConnected) back.focus();
  }

  return (
    <div className={ui.overlay} onMouseDown={(e) => e.target === e.currentTarget && close(false)}>
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        aria-describedby={ask.body ? "confirm-body" : undefined}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            close(false);
          } else if (e.key === "Tab") {
            // two buttons: the focus stays between them
            e.preventDefault();
            (document.activeElement === cancel.current ? ok : cancel).current?.focus();
          }
        }}
        className="w-full max-w-md rounded-2xl border border-bar-line bg-bar p-6 text-ink shadow-bar animate-panel-in"
      >
        <h2 id="confirm-title" className="font-display text-xl font-bold text-ink">
          {ask.title}
        </h2>
        {ask.body && (
          <p id="confirm-body" className="mt-2 whitespace-pre-line text-sm leading-relaxed text-muted">
            {ask.body}
          </p>
        )}
        <div className="mt-6 flex flex-wrap justify-end gap-3">
          <button ref={cancel} type="button" onClick={() => close(false)} className={ui.secondary}>
            Cancel
          </button>
          <button ref={ok} type="button" onClick={() => close(true)} className={ui.primary}>
            {ask.confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
