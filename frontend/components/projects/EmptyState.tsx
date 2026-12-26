/** The design's "Empty state": an icon tile, a title, a message and what to do next. */

import { ui } from "@/components/ui/design";

export default function EmptyState({
  title,
  message,
  children,
}: {
  title: string;
  message: string;
  children: React.ReactNode;
}) {
  return (
    <div className={`${ui.card} flex flex-col items-center gap-3.5 px-8 py-[72px] text-center`}>
      <span className="flex size-14 items-center justify-center rounded-xl bg-canvas">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/rocetri/step-upload.svg" width={24} height={24} alt="" />
      </span>
      <h2 className="font-display text-[22px] font-bold text-ink">{title}</h2>
      <p className="text-sm text-muted">{message}</p>
      {children}
    </div>
  );
}
