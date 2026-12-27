/**
 * The example that goes through the app: the locknut of the Figma screens. It is a part the app
 * really handles (docs/modules/module3: gears, as in the hero, end in manual review).
 */

export const FILE = "locknut.pdf";

/** The five steps: the words beside each card. */
export const STEPS = [
  {
    page: "Upload",
    title: "Upload the drawing",
    lines: ["Drop in a PDF, an image, a DXF, DWG or STEP file.", "It is read automatically, usually in under a minute."],
  },
  {
    page: "Verify",
    title: "Verify what was read",
    lines: ["Every value is listed with the text it came from.", "Fix a mistake by hand, or tell the assistant. Nothing changes until you accept it."],
  },
  {
    page: "Part model",
    title: "Check the part model",
    lines: ["The drawing becomes the features to machine, and the stock they are cut from.", "Anything uncertain is marked before you confirm."],
  },
  {
    page: "Shop setup",
    title: "Set what is free today",
    lines: ["Keep the tools and machines you own in one place, and mark what is in use.", "The plan takes its tools from here."],
  },
  {
    page: "Process plan",
    title: "Approve the process plan",
    lines: ["Each operation comes with its tool and a status.", "Tick off what needs checking, approve it, and the report is ready."],
  },
];

/** A value on the drawing, and the table row it lands in. x, y: its middle on the drawing sheet. */
export type Reading = {
  table: "dimensions" | "threads" | "material";
  row: number;
  id: string;
  onDrawing: string;
  x: number;
  y: number;
  /** The other cells, by column name. */
  cells: Record<string, string>;
};

export const READINGS: Reading[] = [
  { table: "dimensions", row: 0, id: "d1", onDrawing: "Ø40", x: 34, y: 140, cells: { Type: "Diameter", Value: "40", Unit: "mm" } },
  { table: "dimensions", row: 1, id: "d2", onDrawing: "10", x: 327, y: 249, cells: { Type: "Length", Value: "10", Unit: "mm" } },
  { table: "dimensions", row: 2, id: "d3", onDrawing: "Ø30.5", x: 238, y: 236, cells: { Type: "Diameter", Value: "30.5", Unit: "" } },
  { table: "threads", row: 0, id: "t1", onDrawing: "M30×1.5-6H", x: 238, y: 32, cells: { Standard: "ISO metric", Diameter: "30", Pitch: "1.5" } },
  { table: "material", row: 0, id: "m1", onDrawing: "MATL: C45", x: 66, y: 262, cells: { Kind: "Material", Grade: "C45" } },
];

export const FEATURES = [
  { id: "F1", name: "Outer cylinder", params: "Ø40 × 10", location: "0 mm from the left end", confidence: "high" },
  { id: "F2", name: "Internal thread", params: "M30×1.5-6H, through", location: "On axis", confidence: "high" },
  { id: "F3", name: "Chamfer", params: "1 × 45°", location: "Left face", confidence: "medium" },
];

export const TOOLS = [
  { name: "CNMG 12 04 08 turning insert", group: "Turning", owned: 4, free: 3 },
  { name: "External threading insert", group: "Threading", owned: 2, free: 2 },
  { name: "Internal threading bar", group: "Threading", owned: 1, free: 1 }, // set to 0 in the story
  { name: "Twist drill 10 mm", group: "Drilling", owned: 3, free: 3 },
];
export const MACHINES = [
  { name: "CNC lathe", group: "Turning", owned: 1, free: 1 },
  { name: "Vertical machining centre", group: "Milling", owned: 1, free: 1 },
];
/** The tool that turns out to be in use, and the plan step that needs it. */
export const BUSY_TOOL = 2;
export const WAITING_STEP = "40";

export const SETUPS = [
  {
    title: "Setup 1 · turning · left end (as drawn)",
    steps: [
      ["10", "Face the end", "Whole part", "CNMG 12 04 08 insert"],
      ["20", "Rough and finish turn Ø40", "Outer cylinder", "CNMG 12 04 08 insert"],
      ["30", "Drill the core hole", "Internal thread", "Twist drill"],
      ["40", "Cut the M30×1.5 thread", "Internal thread", "Internal threading bar"],
    ],
  },
  {
    title: "Setup 2 · turning · right end",
    steps: [
      ["50", "Face to length", "Whole part", "CNMG 12 04 08 insert"],
      ["60", "Chamfer 1 × 45°", "Chamfer", "CNMG 12 04 08 insert"],
    ],
  },
];
