import { useEffect, useRef, useState } from "react";

export class ApiError extends Error {}
const cache = new Map<string, Promise<any>>();

export function url(path: string, params: Record<string, any> = {}) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== "" && v !== false) p.set(k, v === true ? "1" : String(v));
  const q = p.toString();
  return q ? `${path}?${q}` : path;
}

async function parse(r: Response) {
  if (r.ok) return r.json();
  let msg = `Le serveur a répondu ${r.status}.`;
  try { msg = (await r.json()).error || msg; } catch { /* réponse sans corps JSON */ }
  throw new ApiError(msg);
}

export function get<T>(u: string): Promise<T> {
  if (!cache.has(u)) {
    const p = fetch(u).catch(() => { throw new ApiError("Le serveur CX PULSE ne répond pas. Vérifier que le service est démarré et que le tunnel SSH est ouvert."); }).then(parse);
    p.catch(() => cache.delete(u));
    cache.set(u, p);
    if (cache.size > 300) cache.delete(cache.keys().next().value!);
  }
  return cache.get(u)!;
}

export const post = <T,>(u: string, body: unknown, method = "POST"): Promise<T> =>
  fetch(u, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
    .catch(() => { throw new ApiError("Le serveur CX PULSE ne répond pas."); }).then(parse);

/** Garde les données précédentes à l'écran pendant le chargement suivant. */
export function useApi<T>(u: string | null) {
  const [s, set] = useState<{ data: T | null; error: string | null; loading: boolean; key: string | null }>({ data: null, error: null, loading: !!u, key: null });
  const [n, retry] = useState(0);
  const cur = useRef(u);
  useEffect(() => {
    cur.current = u;
    if (!u) return;
    set((x) => ({ ...x, loading: true, error: null }));
    get<T>(u).then((d) => cur.current === u && set({ data: d, error: null, loading: false, key: u }), (e) => cur.current === u && set({ data: null, error: e.message, loading: false, key: u }));
  }, [u, n]);
  return { ...s, stale: s.key !== u, retry: () => retry((k) => k + 1) };
}

/** Télécharge un export CSV, uniquement après confirmation explicite dans l'interface. */
export async function exportCsv(kind: string, filters: Record<string, any>) {
  const r = await fetch("/api/export", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind, filters, confirm: true }) });
  if (!r.ok) throw new ApiError((await r.json()).error || "Export impossible");
  const name = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") || "")?.[1] || "cxpulse.csv";
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await r.blob());
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  return Number(r.headers.get("X-Rows") || 0);
}
