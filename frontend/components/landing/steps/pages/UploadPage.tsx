/** Upload: the drawing is carried in and dropped, then a line of light reads it. */

import { ease, mix, progress } from "../../hero/timeline";
import { FILE, READINGS } from "../content";
import LocknutSheet, { SHEET } from "../LocknutSheet";
import { at, Button, middle, PageTitle, Pointer, press, type Box, type PageProps } from "../parts";

export default function UploadPage({ p, narrow }: PageProps) {
  const drop: Box = narrow ? { x: 14, y: 106, w: 352, h: 370 } : { x: 88, y: 132, w: 816, h: 376 };
  const send: Box = narrow ? { x: 14, y: 492, w: 144, h: 42 } : { x: 88, y: 526, w: 144, h: 42 };
  const centre = { x: drop.x + drop.w / 2, y: drop.y + drop.h / 2 - 8 };
  const big = narrow ? 0.8 : 1.3;

  const carried = ease(0.12, 0.34, p);
  const dropped = ease(0.33, 0.38, p);
  const reading = ease(0.5, 0.6, p);
  const scan = progress(0.6, 0.86, p);
  const x = mix(drop.x + drop.w + 120, centre.x, carried);
  const y = mix(narrow ? 20 : -20, centre.y, carried);
  const scale = mix(mix(big * 0.72, big * 0.68, dropped), big, reading);
  const lineX = scan * (SHEET.width + 24);

  return (
    <>
      <PageTitle narrow={narrow} title="Upload a drawing" text="It is read automatically. You check the result before anything is planned." />
      <div className="absolute rounded-2xl border-2 border-dashed bg-surface" style={{ ...at(drop), borderColor: `rgba(220,38,38,${0.45 + 0.55 * carried * (1 - reading)})` }}>
        <div className="flex h-full flex-col items-center justify-center gap-3" style={{ opacity: 1 - ease(0.2, 0.3, p) }}>
          <p className="font-display text-[19px] font-bold">Drop your drawing here</p>
          <p className="text-[12px] text-muted">PDF, PNG, JPG, DXF, DWG, DWT or STEP</p>
          <span className="rounded-lg border border-line px-4 py-2 text-[12px] font-semibold">Choose a file</span>
        </div>
        <p className="absolute inset-x-0 bottom-3 text-center text-[12.5px]" style={{ opacity: dropped * (1 - reading) }}>
          Chosen: <b className="font-semibold">{FILE}</b>
        </p>
      </div>
      <Button box={send} on={dropped * (1 - reading)} pressed={press(0.47, p)}>
        {reading > 0.3 ? "Uploading…" : "Upload and read"}
      </Button>
      {!narrow && <p className="absolute text-[12.5px] text-muted" style={{ left: send.x + 160, top: send.y + 12 }}>Reading usually takes under a minute.</p>}

      <div
        className="absolute left-0 top-0 shadow-2xl"
        style={{
          width: SHEET.width,
          height: SHEET.height,
          opacity: ease(0.1, 0.16, p),
          transform: `translate(${x - SHEET.width / 2}px,${y - SHEET.height / 2}px) rotate(${mix(mix(18, -3, carried), 0, reading)}deg) scale(${scale})`,
        }}
      >
        <LocknutSheet />
        {READINGS.map((reading_) => {
          const lit = ease(0, 0.07, scan - reading_.x / (SHEET.width + 24));
          return (
            <span
              key={reading_.id}
              className="absolute -translate-x-1/2 -translate-y-1/2 whitespace-nowrap rounded-[4px] px-1.5 py-0.5 text-[13px] font-semibold leading-none"
              style={{ left: reading_.x, top: reading_.y, backgroundColor: `rgba(242,240,247,${lit * 0.95})`, color: lit > 0.5 ? "#9f1719" : "#f2f0f7" }}
            >
              {reading_.onDrawing}
            </span>
          );
        })}
        {scan > 0 && scan < 1 && (
          <div className="absolute inset-0 overflow-hidden">
            <div className="absolute inset-y-0 w-24 border-r-2 border-ink bg-gradient-to-r from-transparent to-ink/30" style={{ left: lineX - 96 }} />
          </div>
        )}
      </div>
      <Pointer p={p} gone={0.5} stops={[[0.12, { x: drop.x + drop.w + 160, y: narrow ? 50 : 20 }], [0.34, { x: centre.x + 70, y: centre.y + 40 }], [0.46, middle(send)]]} />
    </>
  );
}
