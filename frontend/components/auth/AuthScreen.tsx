/**
 * The frame of Log in (Figma 5:150) and Sign up (5:172): the brand panel on the hero
 * gradient, and the form card. No app header or icon bar (components/shell/AppShell.tsx).
 * Below the large breakpoint the two halves stack (the design is desktop only).
 */

import Link from "next/link";

import { ui } from "@/components/ui/design";

export default function AuthScreen({
  title,
  switchText,
  switchHref,
  switchLabel,
  children,
}: {
  title: string;
  switchText: string;
  switchHref: string;
  switchLabel: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-[var(--full-h)] flex-col font-sans lg:flex-row">
      <div className="flex flex-col items-start justify-center gap-7 bg-gradient-to-b from-hero-top via-hero-middle via-50% to-hero-bottom p-8 text-nav-ink lg:w-[44.44%] lg:p-16">
        <Link href="/" aria-label="Rocetri, go to the home page" className="flex items-center gap-2.5 rounded-lg focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
          <span className="relative block size-11 overflow-hidden rounded-lg bg-ink">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/rocetri/rocetri-symbol-light.svg" width={40} height={40} alt="" className="absolute left-[2px] top-[2px]" />
          </span>
          <span className="font-display text-[22px] font-bold">Rocetri</span>
        </Link>
        <p className="font-display text-[40px] font-bold leading-[1.05] lg:text-[52px]">
          From drawing to
          <br />
          <span className="text-accent">process plan</span>
        </p>
        <p className="max-w-lg text-[17px] leading-[1.55]">
          Check what was read from your drawing, then plan it around the tools you own.
        </p>
      </div>

      <main className="dark-page flex flex-1 items-center justify-center bg-canvas px-4 py-10 text-ink animate-fade-in">
        <div className="flex w-full max-w-[424px] flex-col gap-[18px] rounded-2xl border border-line bg-surface p-8">
          <h1 className="font-display text-[28px] font-bold">{title}</h1>
          {children}
          <p className="text-[13px] text-muted">
            {switchText}{" "}
            <Link href={switchHref} className={`rounded ${ui.link}`}>
              {switchLabel}
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
