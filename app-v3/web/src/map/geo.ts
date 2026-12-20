import { useEffect, useState } from "react";
import { get } from "../api";

export interface Feat { id: string; name: string; gov?: string; c: [number, number]; rings: [number, number][][][]; box: [number, number, number, number] }
export interface Geo { gov: Feat[]; deleg: Feat[]; byId: Record<string, Feat> }
const LON = 9.55, LAT = 33.95, K = 2.3, KX = K * Math.cos((LAT * Math.PI) / 180);
export const px = (lon: number) => (lon - LON) * KX;
export const py = (lat: number) => (lat - LAT) * K;

function feats(fc: any): Feat[] {
  return fc.features.map((f: any) => {
    const polys = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
    const rings = polys.map((p: any) => p.map((r: any) => r.map(([x, y]: [number, number]) => [px(x), py(y)])));
    // îlots de moins de 8 km² environ : retirés du relief, ils formeraient des aiguilles
    const area = (r: [number, number][]) => Math.abs(r.reduce((s, [x, y], i) => { const [u, v] = r[(i + 1) % r.length]; return s + x * v - u * y; }, 0)) / 2;
    if (rings.length > 1) { const big = rings.filter((p: any) => area(p[0]) > 0.004); if (big.length) rings.splice(0, rings.length, ...big); }
    let a = 1e9, b = 1e9, c = -1e9, d = -1e9;
    for (const p of rings) for (const [x, y] of p[0]) { a = Math.min(a, x); b = Math.min(b, y); c = Math.max(c, x); d = Math.max(d, y); }
    return { id: f.properties.id, name: f.properties.name, gov: f.properties.gov, c: [px(f.properties.c[0]), py(f.properties.c[1])], rings, box: [a, b, c, d] };
  });
}
let p: Promise<Geo> | null = null;
export const loadGeo = () => (p ??= Promise.all([get<any>("/api/geo/gouvernorats"), get<any>("/api/geo/delegations")]).then(([g, d]) => {
  const gov = feats(g), deleg = feats(d);
  return { gov, deleg, byId: Object.fromEntries([...gov, ...deleg].map((f) => [f.id, f])) };
}));
export function useGeo() {
  const [g, set] = useState<Geo | null>(null);
  useEffect(() => { loadGeo().then(set, () => { p = null; }); }, []);
  return g;
}
export const path2d = (f: Feat) => f.rings.map((p) => p.map((r) => "M" + r.map(([x, y]) => `${x.toFixed(3)},${(-y).toFixed(3)}`).join("L") + "Z").join("")).join("");
export const hasWebGL = () => {
  try { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); } catch { return false; }
};
