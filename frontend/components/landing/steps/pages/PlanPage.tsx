/** Process plan: the steps fill in, the one whose tool is in use waits, a person approves. */

import { ease } from "../../hero/timeline";
import { SETUPS, WAITING_STEP } from "../content";
import { at, Button, Card, Cell, middle, PageTitle, Pointer, press, Row, TableHead, Warning, type Box, type Column, type PageProps } from "../parts";

const ASKED = 0.6;
const TICKED = 0.72;
const APPROVED = 0.83;
const ROW = 32;
const stepAt = (i: number) => 0.18 + i * 0.045;

export default function PlanPage({ p, narrow }: PageProps) {
  const left = narrow ? 14 : 88;
  const width = narrow ? 352 : 816;
  const approve: Box = narrow ? { x: 246, y: 62, w: 120, h: 36 } : { x: 776, y: 78, w: 128, h: 40 };
  const notice: Box = narrow ? { x: 14, y: 106, w: 352, h: 34 } : { x: 88, y: 134, w: 816, h: 38 };
  const dialog: Box = narrow ? { x: 20, y: 180, w: 340, h: 216 } : { x: 246, y: 190, w: 500, h: 212 };
  const tick: Box = { x: dialog.x + 34, y: dialog.y + 95, w: 18, h: 18 };
  const yes: Box = { x: dialog.x + dialog.w - 148, y: dialog.y + dialog.h - 56, w: 128, h: 38 };
  const columns: Column[] = narrow ? [["Step", 14], ["Operation", 58], ["Status", 278]] : [["Step", 14], ["Operation", 76], ["Feature", 304], ["Tool", 446], ["Status", 690]];

  const approved = p > APPROVED + 0.02;
  const asking = ease(ASKED, ASKED + 0.04, p) * (1 - ease(APPROVED, APPROVED + 0.03, p));
  const ticked = p > TICKED;
  const toCheck = ease(0.44, 0.5, p);

  let y = narrow ? 150 : 184;
  let count = 0;
  return (
    <>
      <PageTitle narrow={narrow} title="Process plan" text={approved ? "Approved version 1." : "Draft version 1. Review each step, then approve."} />
      <Button box={approve} on={ease(0.46, 0.52, p)} pressed={press(ASKED, p)}>
        {approved ? "Go to report →" : "Approve plan"}
      </Button>
      <div
        className={`absolute flex items-center gap-2 overflow-hidden whitespace-nowrap rounded-xl border px-3 ${approved ? "border-ok/40 bg-ok/[0.07]" : "border-caution/50 bg-caution/[0.07]"}`}
        style={{ ...at(notice), opacity: toCheck }}
      >
        {approved ? (
          <span><b className="font-semibold text-ok">✓ Approved.</b> The report can be downloaded.</span>
        ) : (
          <>
            <Warning />
            <span><b className="font-semibold text-caution">Needs review:</b> 1 item to check{narrow ? "" : " before approving. The step concerned is marked in the table."}</span>
          </>
        )}
      </div>

      {SETUPS.map((setup, s) => {
        const box: Box = { x: left, y, w: width, h: 59 + setup.steps.length * ROW + 1 };
        y += box.h + 12;
        return (
          <Card key={setup.title} box={box} shown={ease(0.1 + s * 0.05, 0.2 + s * 0.05, p)}>
            <TableHead title={setup.title} columns={columns} />
            {setup.steps.map(([no, operation, feature, tool]) => {
              const start = stepAt(count++);
              const shown = ease(start, start + 0.06, p);
              const waits = no === WAITING_STEP;
              return (
                <Row key={no} height={ROW} tone={waits ? `rgba(251,191,36,${toCheck * 0.09 * (approved ? 0.4 : 1)})` : undefined}>
                  {waits && <span className="absolute inset-y-0 left-0 w-[3px] bg-caution" style={{ opacity: approved ? 0 : toCheck }} />}
                  <div className="absolute inset-0" style={{ opacity: shown, transform: `translateX(${(1 - shown) * 40}px)` }}>
                    <Cell x={14}>{no}</Cell>
                    <Cell x={columns[1][1]}>{operation}</Cell>
                    {!narrow && <Cell x={304}>{feature}</Cell>}
                    {!narrow && <Cell x={446}>{tool}</Cell>}
                    <Cell x={columns[columns.length - 1][1]}>
                      <b className={`font-semibold ${waits ? "text-accent-light" : ""}`}>{waits ? "Waiting" : "Ready"}</b>
                    </Cell>
                  </div>
                </Row>
              );
            })}
          </Card>
        );
      })}

      {asking > 0 && (
        <>
          <div className="absolute inset-0 bg-black/60" style={{ opacity: asking }} />
          <div className="absolute rounded-2xl border border-line bg-surface px-5 py-4 shadow-2xl" style={{ ...at(dialog), opacity: asking, transform: `translateY(${(1 - asking) * 30}px) scale(${0.94 + asking * 0.06})` }}>
            <p className="font-display text-[20px] font-bold">Approve plan v1</p>
            <p className="mt-1 text-[12.5px] text-muted">An approved version is locked.{narrow ? "" : " A later change makes a new version."}</p>
          </div>
          <div className="absolute inset-0" style={{ opacity: asking }}>
            <div className="absolute flex items-center gap-3 rounded-xl border border-line bg-canvas" style={{ left: dialog.x + 20, top: dialog.y + 80, width: dialog.w - 40, height: 48, paddingLeft: 44 }}>
              <span className="text-[12.5px]"><b className="font-semibold">Step 40</b> {narrow ? "· no threading bar is free" : "· No internal threading bar is free today."}</span>
            </div>
            <span className={`absolute flex items-center justify-center rounded-[4px] border text-[12px] font-bold leading-none ${ticked ? "border-accent bg-accent" : "border-muted"}`} style={at(tick)}>
              {ticked ? "✓" : ""}
            </span>
            <span className="absolute text-[12px] text-muted" style={{ left: dialog.x + 20, top: yes.y + 11 }}>{ticked ? 1 : 0} of 1 acknowledged</span>
            <Button box={yes} on={ticked ? 1 : 0} pressed={press(APPROVED, p)}>Approve plan</Button>
          </div>
        </>
      )}
      <Pointer p={p} gone={0.88} stops={[[0.5, { x: approve.x - 60, y: approve.y + 120 }], [ASKED - 0.01, middle(approve)], [TICKED - 0.01, { x: tick.x + 8, y: tick.y + 9 }], [APPROVED - 0.01, middle(yes)]]} />
    </>
  );
}
