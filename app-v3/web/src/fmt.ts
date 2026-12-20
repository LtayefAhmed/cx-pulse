import type { LayerInfo } from "./types";

const nf = (d: number) => new Intl.NumberFormat("fr-FR", { maximumFractionDigits: d, minimumFractionDigits: 0 });
const cacheNf: Record<number, Intl.NumberFormat> = {};
export const num = (x: number | null | undefined, d = 0) => (x === null || x === undefined ? "n.é." : (cacheNf[d] ??= nf(d)).format(x).replace(/\u202f/g, "\u00a0"));
export const pct = (x: number | null | undefined, d = 1) => (x === null || x === undefined ? "n.é." : `${num(x, d)} %`);
export const unit = (x: number | null | undefined, u: string, d = 1) => (x === null || x === undefined ? "n.é." : u === "/100" ? num(x, d) : `${num(x, d)}${u ? " " + u : ""}`);
export const signed = (x: number, d = 1) => `${x > 0 ? "+" : x < 0 ? "−" : ""}${num(Math.abs(x), d)}`;
export const pl = (n: number | null | undefined, one: string, many = one + "s") => `${num(n)} ${Math.abs(n ?? 0) < 2 ? one : many}`;
/** jeton raccourci dans les listes ; le jeton complet est dans la fiche et les exports */
export const tok = (s: string) => (s.length > 18 ? `${s.slice(0, 10)}…${s.slice(-4)}` : s);
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const MOIS = ["", "janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
export const PRODUCT: Record<string, string> = { mobile: "Mobile", maxbox: "Maxbox" };
export const FAMILY: Record<string, string> = { technique: "Technique", commerciale: "Commerciale", resiliation: "Résiliation", autre: "Autre demande" };
export const VALUE: Record<string, string> = { haute: "Haute", moyenne: "Moyenne", basse: "Basse" };
export const dateFr = (s: string) => new Date(s.length > 10 ? s.replace(" ", "T") : s + "T00:00").toLocaleDateString("fr-FR", { day: "numeric", month: "short" });

// ---- couleurs : bleu-vert -> jaune -> orange -> rouge sombre ; la teinte froide reste distincte du rouge pour les daltoniens
type RGB = [number, number, number];
const hex = (h: string): RGB => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as RGB;
export const HOT = ["#12867f", "#8cc5ab", "#f7c83e", "#f0641e", "#a5101f"];
const SEQ = ["#4a3526", "#8c4a12", "#dc6803", "#ff9c45", "#ffd0a3"];
export const NE = "#3d3d3d";
const mix = (a: RGB, b: RGB, t: number): RGB => [0, 1, 2].map((i) => Math.round(a[i] + (b[i] - a[i]) * t)) as RGB;
const css = (c: RGB) => "#" + c.map((x) => x.toString(16).padStart(2, "0")).join("");

/** position 0..1 sur la rampe ; les repères de la grille (ex. 10, 20, 35) tombent à 0,25, 0,5 et 0,75 */
export function rampPos(v: number, stops: number[]) {
  const s = [0, ...stops, stops[2] + (stops[2] - stops[1]) * 1.6];
  if (v <= 0) return 0;
  for (let i = 0; i < 4; i++) if (v <= s[i + 1]) return (i + (v - s[i]) / (s[i + 1] - s[i])) / 4;
  return 1;
}
export function ramp(t: number, seq = false) {
  const r = seq ? SEQ : HOT;
  const x = Math.max(0, Math.min(0.9999, t)) * 4;
  const i = Math.floor(x);
  return css(mix(hex(r[i]), hex(r[i + 1]), x - i));
}
/** score réseau d'un site : 100 -> vert, 95 / 90 / 80 = repères */
export const qosPos = (q: number) => rampPos(100 - q, [5, 10, 20]);
export const posOf = (layer: LayerInfo, v: number, site = false) => (layer.id === "qos" && site ? qosPos(v) : rampPos(v, layer.stops));
export const colorOf = (layer: LayerInfo, v: number | null | undefined, site = false) => (v === null || v === undefined ? NE : ramp(posOf(layer, v, site), layer.id === "tech"));
/** gravité QoE 0..100 : 0 = aucun signal, quelle que soit la ligne de produit */
export const gravColor = (g: number | null | undefined) => (g === null || g === undefined ? "#b9b9b9" : ramp(g <= 0 ? 0.1 : 0.4 + (0.6 * g) / 100));
export const gradeColor = (s: number | null | undefined) => (s === null || s === undefined ? "#e4e4e4" : s >= 90 ? "#7cc9ad" : s >= 80 ? "#bfe3cf" : s >= 65 ? "#f9d566" : s >= 50 ? "#f58a4b" : "#d4453f");
/** encre lisible sur un fond donné */
export function inkOn(h: string) {
  const [r, g, b] = hex(h).map((x) => { const c = x / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.2 ? "#000" : "#fff";
}
export const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
