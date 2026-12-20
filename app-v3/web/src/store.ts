import { create } from "zustand";
import { SCREENS, type LayerId, type Level, type Meta, type Screen } from "./types";

export interface Filters { product: string; offer: string; segment: string; value: string }
export interface Zone { level: Level; id: string }
export interface Dialog { title: string; body: string; confirm: string; run: () => Promise<string | void> }
export interface State {
  meta: Meta | null; screen: Screen; layer: LayerId; m: number; filters: Filters; zone: Zone; client: string | null; prio: "clients" | "sites" | "segments"; compare: string | null;
  adv: Adv; ask: string | null; agent: boolean; flat: boolean; allSites: boolean; toast: string | null; dialog: Dialog | null;
  set: (p: Partial<State>) => void; go: (level: Level, id: string) => void; up: () => void; openClient: (id: string) => void; setFilter: (p: Partial<Filters>) => void; setAdv: (p: Adv) => void;
}
export const NO_FILTERS: Filters = { product: "", offer: "", segment: "", value: "" };
/** segmentation détaillée de la liste des clients (dates, signaux, seuils), gardée dans l'adresse */
export const ADV_KEYS = ["segs", "act_from", "act_to", "ct_from", "ct_to", "ct_fam", "sig", "type", "qoe_max", "churn_min"] as const;
export type Adv = Partial<Record<(typeof ADV_KEYS)[number], string>>;

export function parentOf(z: Zone, siteDeleg?: string): Zone {
  if (z.level === "site" && siteDeleg) return { level: "deleg", id: siteDeleg };
  if (z.level === "deleg") return { level: "gov", id: z.id.split(".")[0] };
  return { level: "national", id: "tn" };
}

/** délégation d'un site, apprise au fil des données de carte : permet de remonter d'un niveau sans requête */
export const siteHome: Record<string, string> = {};

function fromHash(): Partial<State> {
  const [scr, qs] = location.hash.replace(/^#\/?/, "").split("?");
  const p = new URLSearchParams(qs || "");
  const s: Partial<State> = {};
  if ((SCREENS as readonly string[]).includes(scr)) s.screen = scr as Screen;
  if (p.get("z")) { const [l, ...i] = p.get("z")!.split(":"); s.zone = { level: l as Level, id: i.join(":") }; }
  if (p.get("l")) s.layer = p.get("l") as LayerId;
  if (p.get("m")) s.m = Number(p.get("m"));
  if (p.get("p")) s.prio = p.get("p") as State["prio"];
  s.client = p.get("c");
  s.adv = Object.fromEntries(ADV_KEYS.filter((k) => p.get(k)).map((k) => [k, p.get(k)!]));
  s.filters = { product: p.get("product") || "", offer: p.get("offer") || "", segment: p.get("segment") || "", value: p.get("value") || "" };
  return s;
}

export const useStore = create<State>((set, get) => ({
  meta: null, screen: "carte", layer: "qoe", m: 11, filters: NO_FILTERS, zone: { level: "national", id: "tn" }, client: null, prio: "clients", compare: null,
  adv: {}, ask: null, agent: false, flat: false, allSites: false, toast: null, dialog: null, ...fromHash(),
  set: (p) => set(p),
  go: (level, id) => set({ zone: { level, id }, screen: "carte", compare: null }),
  up: () => { const z = get().zone; if (z.level !== "national") set({ zone: parentOf(z, siteHome[z.id]), compare: null }); },
  openClient: (id) => set({ client: id, screen: "clients" }),
  setFilter: (p) => set({ filters: { ...get().filters, ...p } }),
  setAdv: (p) => set({ adv: Object.fromEntries(Object.entries({ ...get().adv, ...p }).filter(([, v]) => v)) }),
}));

export function toHash(s: State) {
  const p = new URLSearchParams();
  if (s.zone.level !== "national") p.set("z", `${s.zone.level}:${s.zone.id}`);
  if (s.layer !== "qoe") p.set("l", s.layer);
  if (s.m !== 11) p.set("m", String(s.m));
  if (s.screen === "priorites" && s.prio !== "clients") p.set("p", s.prio);
  if (s.screen === "clients" && s.client) p.set("c", s.client);
  for (const [k, v] of Object.entries(s.filters)) if (v) p.set(k, v);
  if (s.screen === "clients") for (const [k, v] of Object.entries(s.adv)) if (v) p.set(k, v);
  const q = p.toString();
  return `#/${s.screen}${q ? "?" + q : ""}`;
}

let own = "";
useStore.subscribe((s) => {
  const h = toHash(s);
  if (h !== own && h !== location.hash) { own = h; history.pushState(null, "", h); }
});
addEventListener("popstate", () => { own = location.hash; useStore.setState({ ...fromHash() }); });
export function openHash(h: string) { own = h; history.pushState(null, "", h); useStore.setState({ zone: { level: "national", id: "tn" }, layer: "qoe", m: 11, ...fromHash() }); }
export const filterParams = (f: Filters) => Object.fromEntries(Object.entries(f).filter(([, v]) => v));
