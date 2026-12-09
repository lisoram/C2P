/**
 * Module 3 (shop setup): every call the /shop page makes. Interim UI, kept separate
 * from lib/api.ts so it can be deleted without touching Modules 1–2.
 *
 * Types come from schema.d.ts (`npm run gen:api`). The backend owns every rule
 * (clamping, ranges, reasons); this file only moves data.
 */

import { ApiError } from "@/lib/api";

import type { components } from "./schema";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
const API = `${BASE_URL}/api/v1`;

type S = components["schemas"];
export type ToolCategory = S["ToolCategory"];
export type ToolTypeSummary = S["ToolTypeSummary"];
export type ToolSummary = S["ToolSummary"];
export type ToolPage = S["ToolPage"];
export type ToolDetail = S["ToolDetail"];
export type MachineType = S["MachineTypeOut"];
export type CatalogueMachine = S["MachineOut"];
export type StarterKit = S["StarterKitSummary"];
export type Shop = S["ShopOut"];
export type ShopSummary = S["ShopSummary"];
export type OwnedTool = S["OwnedTool"];
export type OwnedToolPage = S["OwnedToolPage"];
export type OwnedToolWrite = S["OwnedToolWrite"];
export type OwnedMachine = S["OwnedMachine"];
export type OwnedMachineWrite = S["OwnedMachineWrite"];
export type MachineSpecs = S["MachineSpecs"];
export type ShopWarning = S["ShopWarning"];
export type InventoryEvent = S["InventoryEvent"];
export type ApplyKitResult = S["ApplyKitResult"];
export type AvailabilityResult = S["AvailabilityResult"];
export type ToolReason = NonNullable<S["ToolAvailability"]["unavailable_reason"]>;
export type MachineReason = NonNullable<S["MachineAvailability"]["unavailable_reason"]>;

export const TOOL_REASONS: { value: ToolReason; label: string }[] = [
  { value: "in_use", label: "In use on a job" },
  { value: "worn", label: "Worn" },
  { value: "regrind", label: "Out for regrind" },
  { value: "lost", label: "Lost" },
  { value: "other", label: "Other" },
];
export const MACHINE_REASONS: { value: MachineReason; label: string }[] = [
  { value: "running_job", label: "Running a job" },
  { value: "maintenance", label: "Maintenance" },
  { value: "breakdown", label: "Breakdown" },
  { value: "other", label: "Other" },
];

export { ApiError };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API}${path}`, { cache: "no-store", ...init });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", `Cannot reach the backend at ${BASE_URL}.`);
  }
  if (res.status === 204) return undefined as T;
  if (res.ok) return (await res.json()) as T;
  let body: Partial<S["ErrorEnvelope"]> = {};
  try {
    body = await res.json();
  } catch {
    /* not JSON */
  }
  throw new ApiError(
    res.status,
    body.error?.code ?? `HTTP_${res.status}`,
    body.error?.message ?? `Request failed with HTTP ${res.status}`,
    body.error?.details ?? {},
  );
}

function send(method: string, body?: unknown): RequestInit {
  return body === undefined
    ? { method }
    : { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

/** Query string from the defined, non-empty values. */
function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}

/** Tool codes can contain "/" (inch taps); the backend accepts it encoded. */
const enc = encodeURIComponent;

// ── catalogue (read-only) ────────────────────────────────────────────────────
export function getToolCategories(): Promise<ToolCategory[]> {
  return request("/catalog/tool-categories");
}

export type ToolSearch = {
  category?: string;
  tool_type?: string;
  origin?: "generic_standard" | "vendor" | "all";
  dc_min?: number | null;
  dc_max?: number | null;
  thread?: string;
  iso_group?: "P" | "M" | "K" | "N" | "S" | "H" | "";
  q?: string;
  shop_code?: string;
  page?: number;
  page_size?: number;
};

export function searchTools(search: ToolSearch): Promise<ToolPage> {
  return request(`/catalog/tools${qs(search)}`);
}

export function getToolDetail(toolCode: string): Promise<ToolDetail> {
  return request(`/catalog/tools/${enc(toolCode)}`);
}

export function getMachineTypes(): Promise<MachineType[]> {
  return request("/catalog/machine-types");
}

export function getCatalogueMachines(): Promise<CatalogueMachine[]> {
  return request("/catalog/machines");
}

export function getStarterKits(): Promise<StarterKit[]> {
  return request("/catalog/starter-kits");
}

// ── shop: overview ───────────────────────────────────────────────────────────
const shopPath = (shop: string) => `/shops/${enc(shop)}`;

export function getDefaultShop(): Promise<Shop> {
  return request("/shops/default");
}

export function getSummary(shop: string): Promise<ShopSummary> {
  return request(`${shopPath(shop)}/summary`);
}

export function getWarnings(shop: string): Promise<ShopWarning[]> {
  return request(`${shopPath(shop)}/warnings`);
}

export function getEvents(shop: string, limit = 50): Promise<InventoryEvent[]> {
  return request(`${shopPath(shop)}/events${qs({ limit })}`);
}

// ── shop: step 1, owned ──────────────────────────────────────────────────────
export function getOwnedTools(
  shop: string,
  params: { q?: string; category?: string; only_available?: boolean; page?: number; page_size?: number },
): Promise<OwnedToolPage> {
  return request(`${shopPath(shop)}/tools${qs(params)}`);
}

/** Every owned tool (the list is paged at 200 on the server). */
export async function getAllOwnedTools(shop: string): Promise<OwnedTool[]> {
  const all: OwnedTool[] = [];
  for (let page = 1; ; page++) {
    const res = await getOwnedTools(shop, { page, page_size: 200 });
    all.push(...res.items);
    if (all.length >= res.total || res.items.length === 0) return all;
  }
}

export function setToolOwned(
  shop: string,
  toolCode: string,
  qtyOwned: number,
  updatedBy: string,
): Promise<OwnedToolWrite> {
  return request(
    `${shopPath(shop)}/tools/${enc(toolCode)}`,
    send("PUT", { qty_owned: qtyOwned, updated_by: updatedBy }),
  );
}

export function removeTool(shop: string, toolCode: string, updatedBy: string): Promise<void> {
  return request(`${shopPath(shop)}/tools/${enc(toolCode)}${qs({ updated_by: updatedBy })}`, send("DELETE"));
}

export function applyKit(shop: string, kitCode: string, updatedBy: string): Promise<ApplyKitResult> {
  return request(`${shopPath(shop)}/apply-kit`, send("POST", { kit_code: kitCode, updated_by: updatedBy }));
}

export function getOwnedMachines(shop: string): Promise<OwnedMachine[]> {
  return request(`${shopPath(shop)}/machines`);
}

export function setMachineOwned(
  shop: string,
  machineCode: string,
  qtyOwned: number,
  updatedBy: string,
): Promise<OwnedMachineWrite> {
  return request(
    `${shopPath(shop)}/machines/${enc(machineCode)}`,
    send("PUT", { qty_owned: qtyOwned, updated_by: updatedBy }),
  );
}

export function removeMachine(shop: string, machineCode: string, updatedBy: string): Promise<void> {
  return request(
    `${shopPath(shop)}/machines/${enc(machineCode)}${qs({ updated_by: updatedBy })}`,
    send("DELETE"),
  );
}

export function addCustomMachine(
  shop: string,
  body: { machine_type: string; make?: string; model: string; qty_owned: number; specs: MachineSpecs },
  updatedBy: string,
): Promise<OwnedMachineWrite> {
  return request(`${shopPath(shop)}/machines/custom`, send("POST", { ...body, updated_by: updatedBy }));
}

// ── shop: step 2, free now ───────────────────────────────────────────────────
export type ToolAvailabilityEdit = S["ToolAvailability"];
export type MachineAvailabilityEdit = S["MachineAvailability"];

export function saveAvailability(
  shop: string,
  tools: ToolAvailabilityEdit[],
  machines: MachineAvailabilityEdit[],
  updatedBy: string,
): Promise<AvailabilityResult> {
  return request(
    `${shopPath(shop)}/availability`,
    send("PATCH", { tools, machines, updated_by: updatedBy }),
  );
}

export function markEverythingFree(shop: string, updatedBy: string): Promise<AvailabilityResult> {
  return request(`${shopPath(shop)}/availability/reset`, send("POST", { updated_by: updatedBy }));
}

/** Readable text for an API error, with the backend's code. */
export function describeError(e: unknown): string {
  if (e instanceof ApiError) return `${e.message} (${e.code})`;
  return e instanceof Error ? e.message : String(e);
}

/** "8 Dec, 10:30 pm" in IST. */
export function formatIst(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}
