import type { Archive } from "./types";
export const recorded = import.meta.env.VITE_PUBLIC_SHOWCASE === "true";
let csrf = "";
let saved: Promise<Archive> | null = null;
export async function archive(): Promise<Archive> {
  return (saved ??= fetch("./snapshot.json").then(async (r) => {
    if (!r.ok) throw Error("Recorded inventory could not be loaded.");
    return r.json();
  }));
}
export async function api(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<any> {
  if (recorded) {
    const data = await archive();
    if (method !== "GET")
      throw Error("Run the complete local workbench to inspect new inputs.");
    if (path === "/api/workspace") return data.workspace;
    if (path === "/api/session") return { csrf: "" };
    if (path.startsWith("/api/runs/"))
      return data.workspace.runs.find((r) => r.id === path.split("/")[3]);
    throw Error("This read-only viewer has no live data source.");
  }
  const response = await fetch(path, {
    method,
    headers: {
      ...(body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...(method === "GET" ? {} : { "X-Tracefield-CSRF": csrf }),
    },
    body:
      body === undefined
        ? undefined
        : body instanceof FormData
          ? body
          : JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok)
    throw Error(
      typeof data.error === "string"
        ? data.error
        : "The local operation could not be completed.",
    );
  return data;
}
export async function session() {
  csrf = (await api("/api/session")).csrf;
}
export function exportHref(id: string, format: string) {
  return recorded
    ? `./evidence/${id}.${format}`
    : `/api/runs/${id}/export?format=${format}`;
}
