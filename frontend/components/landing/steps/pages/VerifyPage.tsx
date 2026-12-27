/**
 * Verify: the values leave the drawing for their rows, one turns out to have no unit, the
 * assistant proposes the fix, and the drawing can be confirmed.
 */

import { ease, mix, progress } from "../../hero/timeline";
import { READINGS, type Reading } from "../content";
import LocknutSheet, { SHEET } from "../LocknutSheet";
import {
  at, Button, Card, Cell, HEAD_ROW, middle, PageTitle, Pill, Pointer, press, Row, TableHead, TITLE_ROW, type Box, type Column, type PageProps, type Stop,
} from "../parts";

const FOUND = 0.4;
const OPENED = 0.49;
const SENT = 0.62;
const ACCEPTED = 0.75;
const CONFIRMED = 0.88;
const ROW = 31;
const QUESTION = "d3 is in millimetres";
const RAW = "Raw text";

type Table = Box & { title: string; columns: Column[] };
const wide: Record<Reading["table"], Table> = {
  dimensions: { x: 88, y: 188, w: 534, h: 154, title: "Dimensions", columns: [["#", 14], ["Type", 60], ["Value", 180], ["Unit", 262], [RAW, 366]] },
  threads: { x: 88, y: 354, w: 534, h: 92, title: "Threads", columns: [["#", 14], ["Standard", 60], ["Diameter", 180], ["Pitch", 262], [RAW, 366]] },
  material: { x: 88, y: 458, w: 534, h: 92, title: "Material & heat treatment", columns: [["#", 14], ["Kind", 60], ["Grade", 180], [RAW, 366]] },
};
const slim: Record<Reading["table"], Table> = {
  dimensions: { x: 14, y: 148, w: 352, h: 154, title: "Dimensions", columns: [["#", 14], ["Value", 58], ["Unit", 136], [RAW, 220]] },
  threads: { x: 14, y: 314, w: 352, h: 92, title: "Threads", columns: [["#", 14], ["Diameter", 58], ["Pitch", 136], [RAW, 220]] },
  material: { x: 14, y: 418, w: 352, h: 92, title: "Material & heat treatment", columns: [["#", 14], ["Grade", 58], [RAW, 220]] },
};

const leaves = (i: number) => 0.13 + i * 0.022;
const lands = (i: number) => 0.26 + i * 0.022;

export default function VerifyPage({ p, narrow }: PageProps) {
  const tables = narrow ? slim : wide;
  const confirm: Box = narrow ? { x: 242, y: 62, w: 124, h: 36 } : { x: 490, y: 78, w: 132, h: 40 };
  const status: Box = narrow ? { x: 14, y: 106, w: 352, h: 34 } : { x: 88, y: 138, w: 534, h: 40 };
  const sheet = narrow ? { x: 190, y: 392, scale: 0.78 } : { x: 772, y: 236, scale: 0.63 };
  const robot: Box = narrow ? { x: 306, y: 490, w: 52, h: 52 } : { x: 836, y: 506, w: 58, h: 58 };
  const panel: Box = narrow ? { x: 0, y: 306, w: 380, h: 254 } : { x: 638, y: 60, w: 282, h: 540 };

  const found = ease(FOUND, FOUND + 0.04, p) * (1 - ease(ACCEPTED, ACCEPTED + 0.03, p));
  const fixed = ease(ACCEPTED, ACCEPTED + 0.03, p);
  const confirmed = p > CONFIRMED + 0.02;
  // On a phone the panel covers the tables, so it goes away again once the change is accepted.
  const open = ease(OPENED, OPENED + 0.05, p) * (narrow ? 1 - ease(ACCEPTED + 0.03, ACCEPTED + 0.08, p) : 1);
  const accept: Box = narrow ? { x: 28, y: 198, w: 82, h: 34 } : { x: 28, y: 252, w: 82, h: 34 };
  const send: Box = { x: 206, y: 488, w: 62, h: 34 };
  const inWindow = (box: Box): Box => ({ ...box, x: box.x + panel.x, y: box.y + panel.y });

  const stops: Stop[] = [
    [0.42, { x: robot.x - 80, y: robot.y - 40 }],
    [OPENED - 0.01, middle(robot)],
    ...(narrow ? [] : ([[SENT - 0.01, middle(inWindow(send))]] as Stop[])),
    [ACCEPTED - 0.01, middle(inWindow(accept))],
    [CONFIRMED - 0.01, middle(confirm)],
  ];

  return (
    <>
      <PageTitle narrow={narrow} title="Verify drawing" text="Check what was read, fix mistakes, then confirm." />
      <Button box={confirm} on={fixed} pressed={press(CONFIRMED, p)}>
        {confirmed ? "Confirmed" : "Confirm drawing"}
      </Button>
      <div className="absolute flex items-center gap-2 overflow-hidden whitespace-nowrap rounded-xl border bg-surface px-3" style={{ ...at(status), borderColor: found > 0.5 ? "#ff6b63" : "#2b2a35" }}>
        {confirmed ? <Pill tone="ok">verified</Pill> : <Pill tone="caution">pending</Pill>}
        {found > 0.5 ? (
          <span>
            <b className="font-semibold text-accent-light">Must fix:</b> d3 has no unit.
          </span>
        ) : (
          <span className="text-muted">{fixed > 0.5 ? "Nothing blocks confirming." : "Revision 1"}</span>
        )}
      </div>

      {(Object.keys(tables) as Reading["table"][]).map((key, k) => (
        <Card key={key} box={tables[key]} shown={ease(0.08 + k * 0.03, 0.18 + k * 0.03, p)}>
          <TableHead title={tables[key].title} columns={tables[key].columns} />
          {READINGS.map((reading, i) => {
            if (reading.table !== key) return null;
            const filled = ease(lands(i), lands(i) + 0.05, p);
            const wrong = reading.id === "d3" ? found : 0;
            return (
              <Row key={reading.id} height={ROW} tone={`rgba(220,38,38,${wrong * 0.17})`}>
                {tables[key].columns.map(([name, x]) =>
                  name === RAW ? null : ( // the flown value is already there
                    <Cell key={name} x={x} shown={filled}>
                      {name === "#" ? (
                        <span className={wrong > 0.5 ? "text-accent-light" : "text-muted"}>{reading.id}</span>
                      ) : reading.id === "d3" && name === "Unit" ? (
                        fixed > 0 ? (
                          <span className="-ml-1.5 rounded-[5px] px-1.5 py-0.5" style={{ backgroundColor: `rgba(220,38,38,${fixed * (1 - ease(ACCEPTED + 0.07, ACCEPTED + 0.13, p))})` }}>mm</span>
                        ) : (
                          <b className="font-semibold text-accent-light" style={{ opacity: found }}>missing</b>
                        )
                      ) : (
                        reading.cells[name]
                      )}
                    </Cell>
                  ),
                )}
              </Row>
            );
          })}
        </Card>
      ))}

      <FlyingValues p={p} sheet={sheet} tables={tables} goes={narrow ? ease(0.24, 0.34, p) : 0} />

      <div className="absolute flex items-center justify-center rounded-full bg-accent shadow-bar" style={{ ...at(robot), opacity: ease(0.3, 0.36, p) * (1 - open), transform: `scale(${1 - press(OPENED, p) * 0.1})` }}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/rocetri/robot-arm.svg" width={34} height={34} alt="" />
      </div>
      {open > 0 && <Assistant p={p} narrow={narrow} panel={panel} open={open} accept={accept} send={send} />}
      <Pointer p={p} stops={stops} gone={0.94} />
    </>
  );
}

type FlyingProps = { p: number; sheet: { x: number; y: number; scale: number }; tables: Record<Reading["table"], Table>; goes: number };

/** The drawing, and its values on their way from it to the tables. `goes`: how far the sheet has faded. */
function FlyingValues({ p, sheet, tables, goes }: FlyingProps) {
  return (
    <>
      <div
        className="absolute left-0 top-0 shadow-2xl"
        style={{ width: SHEET.width, height: SHEET.height, opacity: 1 - goes, transform: `translate(${sheet.x - SHEET.width / 2}px,${sheet.y - SHEET.height / 2}px) scale(${sheet.scale})` }}
      >
        <LocknutSheet />
      </div>
      {READINGS.map((reading, i) => {
        const table = tables[reading.table];
        const column = table.columns.find(([name]) => name === RAW)!;
        const fly = ease(leaves(i), lands(i), p);
        const lit = 1 - ease(lands(i), lands(i) + 0.05, p);
        const from = { x: sheet.x + (reading.x - SHEET.width / 2) * sheet.scale, y: sheet.y + (reading.y - SHEET.height / 2) * sheet.scale };
        const to = { x: table.x + column[1] - 6, y: table.y + TITLE_ROW + HEAD_ROW + (reading.row + 0.5) * ROW + 1 };
        return (
          <span
            key={reading.id}
            className="absolute left-0 top-0 whitespace-nowrap rounded-[5px] px-1.5 py-0.5 text-[13px] font-semibold leading-none"
            style={{
              backgroundColor: `rgba(242,240,247,${lit * 0.95})`,
              color: lit > 0.5 ? "#9f1719" : "#f2f0f7",
              transform: `translate(${mix(from.x, to.x, fly)}px,${mix(from.y, to.y, fly) - Math.sin(fly * Math.PI) * 46}px) translate(${mix(-50, 0, fly)}%,-50%) scale(${mix(sheet.scale, 1, fly) + Math.sin(fly * Math.PI) * 0.25})`,
            }}
          >
            {reading.onDrawing}
          </span>
        );
      })}
    </>
  );
}

function Assistant({ p, narrow, panel, open, accept, send }: { p: number; narrow: boolean; panel: Box; open: number; accept: Box; send: Box }) {
  const typed = QUESTION.slice(0, Math.round(QUESTION.length * progress(0.54, SENT - 0.02, p)));
  const asked = ease(SENT, SENT + 0.03, p);
  const answered = ease(SENT + 0.04, SENT + 0.08, p);
  const accepted = p > ACCEPTED + 0.01;
  return (
    <div className={`absolute z-10 border-line bg-surface shadow-2xl ${narrow ? "rounded-t-2xl border-t" : "border-l"}`} style={{ ...at(panel), transform: narrow ? `translateY(${(1 - open) * 100}%)` : `translateX(${(1 - open) * 100}%)` }}>
      <p className="px-3.5 pt-3 font-semibold">Assistant</p>
      <p className="px-3.5 text-[11.5px] text-muted">About this drawing&apos;s data.</p>
      <p className="absolute right-3.5 rounded-xl rounded-br-sm bg-bar-tile px-3 py-2" style={{ top: narrow ? 14 : 72, opacity: asked, transform: `translateY(${(1 - asked) * 14}px)` }}>
        {QUESTION}
      </p>
      <div className="absolute inset-x-3.5 rounded-lg border border-line bg-canvas px-3.5 py-3" style={{ top: narrow ? 92 : 128, height: narrow ? 148 : 174, opacity: answered, transform: `translateY(${(1 - answered) * 14}px)` }}>
        <p className="font-semibold">Proposed change</p>
        <p className="mt-0.5 text-[12px] text-muted">d3 · unit</p>
        <p className="mt-2">
          empty → <b className="font-semibold">mm</b>
        </p>
      </div>
      <div className="absolute inset-0" style={{ opacity: answered }}>
        {accepted ? (
          <p className="absolute font-semibold text-ok" style={{ left: accept.x, top: accept.y + 8 }}>✓ Accepted</p>
        ) : (
          <>
            <Button box={accept} pressed={press(ACCEPTED, p)}>Accept</Button>
            <Button box={{ ...accept, x: accept.x + 90, w: 74 }} quiet>Ignore</Button>
          </>
        )}
      </div>
      {!narrow && (
        <>
          <p className="absolute inset-x-3.5 rounded-lg border border-accent-light bg-canvas px-3 py-2.5" style={{ top: 412, height: 66 }}>
            {asked < 0.5 && typed ? typed : <span className="text-muted">Type your question or change…</span>}
          </p>
          <Button box={send} on={typed && asked < 0.5 ? 1 : 0} pressed={press(SENT, p)}>Send</Button>
        </>
      )}
    </div>
  );
}
