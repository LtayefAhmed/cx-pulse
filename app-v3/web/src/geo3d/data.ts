import { useEffect, useState } from "react";
import { get, url } from "../api";
import { num, signed } from "../fmt";
import type { MapData } from "../types";

export type MetricId = "ecart" | "qos" | "incidents" | "risque" | "alerte";
export interface Metric { id: MetricId; label: string; title: string; layer: "churn" | "qos" | "qoe"; m: number; low?: boolean; what: string; fmt: (v: number) => string; tick: (v: number) => string }
const p1 = (v: number) => `${num(v, 1)} %`;
export const METRICS: Metric[] = [
  { id: "ecart", label: "Churn vs national", title: "Écart de churn avec la moyenne nationale", layer: "churn", m: 10, what: "churn observé", fmt: (v) => `${signed(v, 1)} pt`, tick: (v) => signed(v, 1) },
  { id: "qos", label: "Score réseau", title: "Score réseau QoS sur 100", layer: "qos", m: 11, low: true, what: "score réseau moyen", fmt: (v) => `${num(v, 1)} / 100`, tick: (v) => num(v, 1) },
  { id: "incidents", label: "Incidents 30 jours", title: "Incidents sur 30 jours, novembre 2026", layer: "qos", m: 11, what: "incidents réseau en novembre", fmt: (v) => `${num(v)} incident${v >= 2 ? "s" : ""}`, tick: (v) => num(v) },
  { id: "risque", label: "Risque de départ", title: "Risque de départ prédit, novembre 2026", layer: "churn", m: 11, what: "risque moyen prédit par le modèle", fmt: p1, tick: (v) => num(v, 1) },
  { id: "alerte", label: "Signal d'alerte", title: "Part de clients avec un signal d'alerte", layer: "qoe", m: 11, what: "clients évalués avec au moins un signal", fmt: p1, tick: (v) => num(v, 1) },
];
/** une seule teinte, du sombre au clair : plus c'est clair, plus la situation est défavorable */
export const STEPS: [number, number, number][] = [[74, 42, 16], [128, 66, 10], [190, 92, 0], [255, 121, 0], [255, 190, 125]];
export const GREY: [number, number, number] = [84, 84, 84];

export interface Pt { id: string; name: string; v: number | null; n: number; unit: string; lat?: number; lon?: number; deleg?: string }
const value = (k: Metric, v: number | null, mean: number | null, total: number | null | undefined, site: boolean) =>
  k.id === "ecart" ? (v === null || total == null ? null : v - total) : k.id === "qos" ? (site ? v : mean) : k.id === "incidents" ? null : v;

export function rowsOf(k: Metric, d: MapData | null, national: number | null | undefined, inc: Record<string, number>): Pt[] {
  if (!d?.available) return [];
  return d.zones.map((z) => ({ id: z.id, name: z.name, n: z.n, unit: d.level === "site" ? "clients" : d.layer.n, lat: z.lat, lon: z.lon, deleg: z.deleg, v: k.id === "incidents" ? inc[z.id] ?? null : value(k, z.v, z.mean, national, d.level === "site") }));
}

/** quatre seuils aux quintiles des valeurs affichées ; intervalles égaux si les quintiles se confondent */
export function breaks(vals: (number | null)[]): number[] {
  const s = vals.filter((v): v is number => v !== null).sort((a, b) => a - b);
  if (!s.length) return [];
  const at = [0.2, 0.4, 0.6, 0.8], b = at.map((q) => s[Math.min(s.length - 1, Math.floor(q * s.length))]), a = s[0], z = s.at(-1)!;
  if (b.every((v, i) => v - (i ? b[i - 1] : a) >= 0.1)) return b;
  return z - a >= 0.5 ? at.map((q) => a + q * (z - a)) : [a];
}
export function stepOf(v: number | null, br: number[], low?: boolean) {
  if (v === null || !br.length) return -1;
  if (br.length === 1) return 2;
  const i = br.filter((b) => v >= b).length;
  return low ? 4 - i : i;
}

/** incidents du mois par gouvernorat : lus dans la fiche de zone, l'API carte ne les donne pas */
export function useIncidents(on: boolean, ids: string[]) {
  const [r, set] = useState<Record<string, number>>({});
  const key = ids.join();
  useEffect(() => {
    if (!on || !key) return;
    let live = true;
    const q = key.split(",");
    const run = async () => { for (let id = q.shift(); id && live; id = q.shift()) { const k = id; await get<any>(url(`/api/zone/gov/${k}`, { m: 11 })).then((z) => { if (live && z.reseau) set((x) => ({ ...x, [k]: z.reseau.incidents })); }, () => {}); } };
    for (let i = 0; i < 4; i++) run();
    return () => { live = false; };
  }, [on, key]);
  return r;
}

/** écarts au national de tous les mois observés : une seule échelle pour que la relecture reste comparable */
export function useChurnRange(on: boolean, fp: Record<string, any>) {
  const [r, set] = useState<number[]>([]);
  const key = JSON.stringify(fp);
  useEffect(() => {
    set([]);
    if (!on) return;
    let live = true;
    Promise.all([2, 3, 4, 5, 6, 7, 8, 9, 10].map((m) => get<MapData>(url("/api/map", { layer: "churn", level: "gov", m, ...fp }))))
      .then((ds) => live && set(ds.flatMap((d) => (d.total?.v == null ? [] : d.zones.filter((z) => z.v !== null).map((z) => z.v! - d.total!.v!)))), () => {});
    return () => { live = false; };
  }, [on, key]);
  return r;
}

/** Les coordonnées sont arrondies à 1 km : les sites confondus sont écartés en spirale pour rester cliquables. */
export function spread(p: Pt[]): (Pt & { pos: [number, number] })[] {
  const seen: Record<string, number> = {};
  return p.filter((z) => z.lat !== undefined && z.lon !== undefined).sort((a, b) => a.id.localeCompare(b.id)).map((z) => {
    const k = `${z.lat},${z.lon}`, i = (seen[k] = (seen[k] ?? -1) + 1), a = i * 2.4, d = 0.0028 * Math.sqrt(i);
    return { ...z, pos: [z.lon! + d * Math.cos(a) * 1.24, z.lat! + d * Math.sin(a)] };
  });
}
