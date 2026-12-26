/**
 * Field descriptions for each extraction section, read from the committed
 * OpenAPI schema, so the editor follows the backend schema (field order, types,
 * enum options, required fields) without a second copy here.
 */

import openapi from "./api/openapi.json";

export type FieldKind = "string" | "number" | "integer" | "boolean" | "enum" | "string_list";

export interface FieldSpec {
  name: string;
  label: string;
  kind: FieldKind;
  options: string[];   // enum only
  required: boolean;
  nullable: boolean;   // optional: can be cleared (sent as null)
  description?: string;
}

/** The 10 editable list sections, in schema order. p1_check is read-only. */
export const SECTIONS = [
  "metadata", "material", "notes", "features", "dimensions",
  "tolerances", "gdt", "threads", "surface_finish", "unclassified",
] as const;
export type Section = (typeof SECTIONS)[number];

export const SECTION_LABELS: Record<Section, string> = {
  metadata: "Metadata (title block)",
  material: "Material & heat treatment",
  notes: "Notes",
  features: "Features",
  dimensions: "Dimensions",
  tolerances: "Tolerances",
  gdt: "GD&T",
  threads: "Threads",
  surface_finish: "Surface finish",
  unclassified: "Unclassified",
};

/** Not shown or edited: ids are assigned by the backend, boxes are drawing coordinates. */
const HIDDEN = new Set(["id", "box_2d"]);

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type JsonSchema = Record<string, any>;
const schemas: Record<string, JsonSchema> = (openapi as JsonSchema).components.schemas;

function describe(name: string, spec: JsonSchema, required: boolean): FieldSpec {
  const variants: JsonSchema[] = spec.anyOf ?? [spec];
  const nullable = variants.some((v) => v.type === "null");
  const main = variants.find((v) => v.type !== "null") ?? {};
  let kind: FieldKind = "string";
  if (main.enum) kind = "enum";
  else if (main.type === "number") kind = "number";
  else if (main.type === "integer") kind = "integer";
  else if (main.type === "boolean") kind = "boolean";
  else if (main.type === "array") kind = "string_list";
  return {
    name,
    label: name.replace(/_/g, " "),
    kind,
    options: main.enum ?? [],
    required,
    nullable: nullable || !required,
    description: spec.description,
  };
}

/**
 * Fields that exist only in a verification draft (the backend's VerifiedDimensionItem), not in
 * the extraction schema the OpenAPI file describes: what a dimension along a turned part's
 * axis spans, typed by the reviewer (automatic spans did not work, Module 2.5 Phase C).
 */
const SPAN_HELP =
  "Only for a length along a turned part's axis: left_end, right_end, <feature id>:left or " +
  "<feature id>:right; one point with several names joined by = (f2:right=f3:left).";
const VERIFY_ONLY: Partial<Record<Section, FieldSpec[]>> = {
  dimensions: [
    { name: "span_from", label: "span from", kind: "string", options: [], required: false, nullable: true,
      description: `${SPAN_HELP} The point nearer the left.` },
    { name: "span_to", label: "span to", kind: "string", options: [], required: false, nullable: true,
      description: `${SPAN_HELP} The point nearer the right.` },
  ],
};

function sectionFields(section: Section): FieldSpec[] {
  const ref: string = schemas.ExtractionResult.properties[section].items.$ref;
  const item = schemas[ref.split("/").pop()!];
  const required = new Set<string>(item.required ?? []);
  const fields = Object.entries(item.properties as Record<string, JsonSchema>)
    .filter(([name]) => !HIDDEN.has(name))
    .map(([name, spec]) => describe(name, spec, required.has(name)));
  return [...fields, ...(VERIFY_ONLY[section] ?? [])];
}

export const FIELDS: Record<Section, FieldSpec[]> = Object.fromEntries(
  SECTIONS.map((s) => [s, sectionFields(s)]),
) as Record<Section, FieldSpec[]>;

/** Sections whose items have an `id` in the schema (metadata and unclassified don't). */
export function hasIds(section: Section): boolean {
  const ref: string = schemas.ExtractionResult.properties[section].items.$ref;
  return "id" in schemas[ref.split("/").pop()!].properties;
}

/** Display text for a stored value. */
export function show(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (Array.isArray(value)) return value.join(", ");
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

/**
 * Turn an input's text into the value to send. Returns `undefined` when the
 * input is empty (meaning: clear the field), or throws with a message.
 */
export function parse(field: FieldSpec, text: string): unknown {
  const t = text.trim();
  if (t === "") return undefined;
  switch (field.kind) {
    case "number": {
      const n = Number(t);
      if (!Number.isFinite(n)) throw new Error(`${field.label} must be a number`);
      return n;
    }
    case "integer": {
      const n = Number(t);
      if (!Number.isInteger(n)) throw new Error(`${field.label} must be a whole number`);
      return n;
    }
    case "boolean":
      return t === "true";
    case "string_list":
      return t.split(",").map((s) => s.trim()).filter(Boolean);
    default:
      return t;
  }
}

/** The text an input starts with, for a stored value. */
export function toInput(field: FieldSpec, value: unknown): string {
  if (value === null || value === undefined) return "";
  if (field.kind === "boolean") return value ? "true" : "false";
  return show(value);
}
