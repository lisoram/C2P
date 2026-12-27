"use client";

/**
 * The button that opens the assistant on Verify, Part model and Process plan: a 60 px red
 * circle with the robotic arm, and a small "Assistant" pill 6 px under it, one button. The pill
 * sits 14 px above the window's bottom, the right edge 24 px from the side. Hidden while the
 * panel is open (the panels render it only then). Pages with it leave room at the bottom
 * (BUTTON_ROOM), so it never covers the last row or button.
 */

import { forwardRef } from "react";

/** Bottom padding for a page that shows the button (circle + pill + gaps, about 100 px). */
export const BUTTON_ROOM = "pb-32";

const AssistantButton = forwardRef<HTMLButtonElement, { label: string; title: string; onClick: () => void }>(
  function AssistantButton({ label, title, onClick }, ref) {
    return (
      <button
        ref={ref}
        type="button"
        onClick={onClick}
        aria-label={label}
        title={title}
        className="group fixed bottom-[14px] right-6 z-30 flex flex-col items-center gap-1.5 rounded-full animate-fade-in focus-visible:outline-none"
      >
        <span className="flex size-[60px] items-center justify-center rounded-full bg-accent shadow-bar transition-colors duration-200 ease-out group-hover:bg-accent-light group-focus-visible:outline group-focus-visible:outline-2 group-focus-visible:outline-offset-2 group-focus-visible:outline-accent-light">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/rocetri/robot-arm.svg" width={36} height={36} alt="" />
        </span>
        <span className="rounded-full border border-bar-line bg-bar px-2 py-0.5 text-[11px] font-medium text-ink">Assistant</span>
      </button>
    );
  },
);

export default AssistantButton;
