/** Shop setup: the numbers count up, one tool turns out to be in use, the shop is checked. */

import { ease } from "../../hero/timeline";
import { BUSY_TOOL, MACHINES, TOOLS } from "../content";
import { Button, Card, Cell, middle, PageTitle, Pointer, press, Row, TableHead, type Box, type Column, type PageProps } from "../parts";

const TAKEN = 0.52;
const SAVED = 0.68;
const CHECKED = 0.87;

const sum = (items: { owned: number; free: number }[], key: "owned" | "free") => items.reduce((n, item) => n + item[key], 0);

export default function ShopPage({ p, narrow }: PageProps) {
  const ROW = narrow ? 31 : 34;
  const left = narrow ? 14 : 88;
  const width = narrow ? 352 : 816;
  const check: Box = narrow ? { x: 226, y: 62, w: 140, h: 36 } : { x: 646, y: 78, w: 258, h: 40 };
  const taken = p > TAKEN;
  const saved = p > SAVED + 0.02;
  const waiting = taken && !saved ? 1 : 0;
  const count = ease(0.12, 0.34, p);
  const stats: [string, number][] = [
    ["tool types", TOOLS.length],
    ["tools owned", sum(TOOLS, "owned")],
    ["tools free now", sum(TOOLS, "free") - (saved ? 1 : 0)],
    ["machines owned", sum(MACHINES, "owned")],
    ["machines free now", sum(MACHINES, "free")],
  ];
  const shownStats = narrow ? stats.slice(1, 3) : stats;
  const gap = 12;
  const statWidth = (width - gap * (shownStats.length - 1)) / shownStats.length;
  const statY = narrow ? 108 : 132;
  const tabs = statY + 74;
  const save: Box = { x: left + width - 148, y: tabs, w: 148, h: 34 };
  const tools: Box = { x: left, y: tabs + 46, w: width, h: 59 + TOOLS.length * ROW + 1 };
  const machines: Box = { x: left, y: tools.y + tools.h + 10, w: width, h: 59 + MACHINES.length * ROW };
  const columns = (first: string): Column[] => (narrow ? [[first, 14], ["Free now", 262]] : [[first, 14], [first === "Tool" ? "Category" : "Type", 400], ["Owned", 530], ["Free now", 640]]);
  const freeX = narrow ? 240 : 618;
  const minus: Box = { x: left + freeX, y: tools.y + 59 + BUSY_TOOL * ROW + (ROW - 24) / 2, w: 24, h: 24 };

  const row = (item: (typeof TOOLS)[number], i: number, tool: boolean) => {
    const busy = tool && i === BUSY_TOOL && taken;
    const free = busy ? 0 : item.free;
    const shown = ease(0.2 + (tool ? i : i + 4) * 0.03, 0.28 + (tool ? i : i + 4) * 0.03, p);
    return (
      <Row key={item.name} height={ROW} tone={busy && !saved ? "rgba(125,211,252,.07)" : free < item.owned ? "rgba(251,191,36,.07)" : undefined}>
        <div className="absolute inset-0" style={{ opacity: shown, transform: `translateX(${(1 - shown) * 30}px)` }}>
          <Cell x={14}>
            {narrow ? item.name.replace(" turning", "") : item.name}
            {busy && !saved && !narrow && <span className="ml-2 text-xs font-semibold text-info">changed, not saved</span>}
          </Cell>
          {!narrow && <Cell x={400}>{item.group}</Cell>}
          {!narrow && <Cell x={530}>{item.owned}</Cell>}
          <Cell x={freeX}>
            <span className="flex items-center gap-1.5">
              <Step pressed={busy || (tool && i === BUSY_TOOL) ? press(TAKEN, p) : 0}>−</Step>
              <span className={`w-12 text-center ${free === 0 ? "font-semibold text-accent-light" : ""}`}>
                <b>{free}</b> of {item.owned}
              </span>
              <Step>+</Step>
            </span>
          </Cell>
        </div>
      </Row>
    );
  };

  return (
    <>
      <PageTitle narrow={narrow} title="Shop setup" text="Check what is free today." />
      <Button box={check} on={waiting ? 0 : 1} pressed={press(CHECKED, p)}>
        {p > CHECKED + 0.02 ? "Tools checked ✓" : narrow ? "Tools checked" : "Tools checked, go to process plan →"}
      </Button>
      {shownStats.map(([label, value], i) => (
        <Card key={label} box={{ x: left + i * (statWidth + gap), y: statY, w: statWidth, h: 62 }} shown={ease(0.08 + i * 0.02, 0.16 + i * 0.02, p)} className="px-4 py-2">
          <p className="font-display text-[22px] font-bold leading-tight">{Math.round(value * count)}</p>
          <p className="text-[11.5px] text-muted">{label}</p>
        </Card>
      ))}
      <Button box={{ x: left, y: tabs, w: narrow ? 98 : 124, h: 34 }} quiet>{narrow ? "We own" : "1 · What we own"}</Button>
      <Button box={{ x: left + (narrow ? 104 : 132), y: tabs, w: narrow ? 90 : 142, h: 34 }}>{narrow ? "Free now" : "2 · What’s free now"}</Button>
      <Button box={save} on={waiting} pressed={press(SAVED, p)}>
        Save changes{waiting ? " (1)" : ""}
      </Button>
      <Card box={tools} shown={ease(0.14, 0.24, p)}>
        <TableHead title={`Tools (${TOOLS.length})`} columns={columns("Tool")} />
        {TOOLS.map((item, i) => row(item, i, true))}
      </Card>
      <Card box={machines} shown={ease(0.2, 0.3, p)}>
        <TableHead title={`Machines (${MACHINES.length})`} columns={columns("Machine")} />
        {MACHINES.map((item, i) => row(item, i, false))}
      </Card>
      <Pointer p={p} gone={0.93} stops={[[0.42, { x: minus.x - 90, y: minus.y + 90 }], [TAKEN - 0.01, { x: minus.x + 10, y: minus.y + 10 }], [SAVED - 0.01, middle(save)], [CHECKED - 0.01, middle(check)]]} />
    </>
  );
}

function Step({ pressed = 0, children }: { pressed?: number; children: string }) {
  return (
    <span className="flex size-6 items-center justify-center rounded-md border border-line leading-none" style={{ backgroundColor: `rgba(220,38,38,${pressed})` }}>
      {children}
    </span>
  );
}
