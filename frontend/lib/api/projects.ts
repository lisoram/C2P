/** Projects: your folders of drawings. */

import { json, request } from "./request";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Project = Schemas["ProjectOut"];
export type ProjectDrawing = Schemas["ProjectDrawingOut"];

export function listProjects(): Promise<Project[]> {
  return request("/projects");
}

export function createProject(name: string, description: string): Promise<Project> {
  return request("/projects", json("POST", { name, description }));
}

export function getProject(id: string): Promise<Project> {
  return request(`/projects/${encodeURIComponent(id)}`);
}

export function renameProject(id: string, name: string): Promise<Project> {
  return request(`/projects/${encodeURIComponent(id)}`, json("PATCH", { name }));
}

export function listProjectDrawings(id: string): Promise<ProjectDrawing[]> {
  return request(`/projects/${encodeURIComponent(id)}/drawings`);
}

/** Sent after a rename, so the header's breadcrumb follows. */
export const PROJECT_RENAMED = "c2p:project-renamed";
