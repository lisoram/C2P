/** Part model: the features come up one by one, then the stock, then it is confirmed. */

import { ease } from "../../hero/timeline";
import { FEATURES } from "../content";
import { Button, Card, Cell, middle, PageTitle, Pill, Pointer, press, Row, TableHead, Warning, at, type Box, type Column, type PageProps } from "../parts";

/** When each feature comes up; NutView lights the same one on the part. */
export const featureAt = (i: number) => 0.24 + i * 0.15;
const CONFIRMED = 0.87;

export default function PartModelPage({ p, narrow }: PageProps) {
  const confirm: Box = narrow ? { x: 236, y: 62, w: 130, h: 36 } : { x: 750, y: 78, w: 154, h: 40 };
  const status: Box = narrow ? { x: 14, y: 106, w: 352, h: 34 } : { x: 88, y: 138, w: 816, h: 40 };
  const list: Box = narrow ? { x: 14, y: 150, w: 352, h: 239 } : { x: 88, y: 190, w: 540, h: 257 };
  const columns: Column[] = narrow ? [["Feature", 14], ["Params", 138], ["Confidence", 276]] : [["Feature", 14], ["Params", 142], ["Location", 294], ["Confidence", 452]];
  const height = narrow ? 60 : 66;
  const confirmed = p > CONFIRMED + 0.02;
  const side = (y: number, h: number): Box => ({ x: 642, y, w: 262, h });

  return (
    <>
      <PageTitle narrow={narrow} title="Part model" text="The features to be machined, and the stock they are cut from. Draft version 1." />
      <Button box={confirm} on={ease(0.76, 0.8, p)} pressed={press(CONFIRMED, p)}>
        {confirmed ? "Confirmed" : narrow ? "Confirm" : "Confirm part model"}
      </Button>
      <div className="absolute flex items-center gap-2 whitespace-nowrap rounded-xl border border-line bg-surface px-3" style={at(status)}>
        <Pill tone={confirmed ? "ok" : "caution"}>{confirmed ? "confirmed" : "draft"}</Pill>
        <b className="font-semibold">Part model v1</b>
        <span className="text-muted">{narrow ? "" : "from verified version 1 · "}{p > 0.76 ? "Nothing blocks confirming." : ""}</span>
      </div>

      <Card box={list} shown={ease(0.1, 0.2, p)}>
        <TableHead title={`Features (${FEATURES.filter((_, i) => p > featureAt(i)).length})`} columns={columns} />
        {FEATURES.map((feature, i) => {
          const shown = ease(featureAt(i), featureAt(i) + 0.05, p);
          const now = shown * (1 - ease(featureAt(i) + 0.1, featureAt(i) + 0.15, p)); // the one being shown on the part
          const unsure = feature.confidence !== "high";
          return (
            <Row key={feature.id} height={height} tone={`rgba(220,38,38,${now * 0.2})`}>
              <div className="absolute inset-0" style={{ opacity: shown, transform: `translateX(${(1 - shown) * 34}px)` }}>
                <Cell x={14}>
                  <span className="block font-mono text-[11px] text-muted">{feature.id}</span>
                  <b className="font-semibold">{feature.name}</b>
                </Cell>
                <Cell x={columns[1][1]}>{narrow ? feature.params.replace(", through", "") : feature.params}</Cell>
                {!narrow && <Cell x={294}>{feature.location}</Cell>}
                <Cell x={columns[columns.length - 1][1]}>
                  <Pill tone={unsure ? "caution" : "ok"}>{feature.confidence}</Pill>
                </Cell>
              </div>
            </Row>
          );
        })}
      </Card>

      {narrow ? (
        <Card box={{ x: 14, y: 400, w: 352, h: 144 }} shown={ease(0.66, 0.74, p)} className="px-3.5 py-3">
          <Stock />
        </Card>
      ) : (
        <>
          <Card box={side(190, 78)} shown={ease(0.14, 0.24, p)} className="px-3.5 py-3">
            <p className="font-semibold">Material</p>
            <p className="mt-1">C45 <span className="text-muted">· on the drawing: “MATL: C45”</span></p>
          </Card>
          <Card box={side(280, 78)} shown={ease(0.18, 0.28, p)} className="px-3.5 py-3">
            <p className="font-semibold">Bounding box</p>
            <p className="mt-1">40 × 40 × 10 mm <span className="text-muted">· turned part</span></p>
          </Card>
          <Card box={side(370, 122)} shown={ease(0.66, 0.74, p)} className="px-3.5 py-3">
            <Stock />
          </Card>
          <div className="absolute flex items-center gap-2 text-caution" style={{ left: 88, top: 460, opacity: ease(0.62, 0.68, p) }}>
            <Warning /> <span>F3 is a medium-confidence reading: check it against the drawing.</span>
          </div>
        </>
      )}
      <Pointer p={p} gone={0.93} stops={[[0.78, { x: confirm.x - 60, y: confirm.y + 120 }], [CONFIRMED - 0.01, middle(confirm)]]} />
    </>
  );
}

function Stock() {
  return (
    <>
      <p className="font-semibold">Stock</p>
      <p className="mt-1 font-display text-[17px] font-bold">Round bar Ø46 × 16 mm</p>
      <p className="mt-2 flex flex-wrap gap-1.5">
        <Pill tone="plain">C45</Pill>
        <Pill tone="plain">suggested</Pill>
        <Pill tone="plain">allowance 3 mm/side</Pill>
      </p>
    </>
  );
}
