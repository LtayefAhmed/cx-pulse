import { Box, ChevronRight, Crosshair, Map as MapIcon, RadioTower, X } from "lucide-react";
import { Component, lazy, Suspense, useEffect, useMemo, useState, type ReactNode } from "react";
import { url, useApi } from "../api";
import { cap, NE, num, pl, PRODUCT, ramp, tok, unit } from "../fmt";
import { filterParams, siteHome, useStore } from "../store";
import type { HoverInfo } from "../three/Stage";
import type { CustomerRow, LayerInfo, MapData, ZoneRow } from "../types";
import { Failure, Hint } from "../ui/bits";
import { hasWebGL, useGeo } from "./geo";
import Map2D from "./Map2D";
import PulseLine from "./PulseLine";
import ZoneSheet from "./ZoneSheet";

const Stage = lazy(() => import("../three/Stage"));
const GL = hasWebGL();

class Guard extends Component<{ fallback: ReactNode; children: ReactNode }, { bad: boolean }> {
  state = { bad: false };
  static getDerivedStateFromError() { return { bad: true }; }
  render() { return this.state.bad ? this.props.fallback : this.props.children; }
}

function Legend({ layer, site, flat }: { layer: LayerInfo; site: boolean; flat: boolean }) {
  const qs = layer.id === "qos" && site, seq = layer.id === "tech";
  const stops = qs ? ["95", "90", "80"] : layer.stops.map((s) => num(s));
  return (
    <div className="legend3d">
      <b>{qs ? "Score réseau du site" : layer.title}</b>
      <div className="ramp" style={{ background: `linear-gradient(90deg, ${Array.from({ length: 17 }, (_, i) => `${ramp(i / 16, seq)} ${(100 * i) / 16}%`).join(",")})` }} />
      <div className="ramp-t">{stops.map((s, i) => <span key={s} style={{ left: `${25 * (i + 1)}%` }}>{s}{qs ? "" : ` ${layer.unit}`}</span>)}</div>
      <p><i style={{ background: NE }} />Non évalué{layer.filters ? " (moins de 10 clients)" : ""}</p>
      {!flat && <p>{qs ? "Colonne haute : site plus dégradé" : "Hauteur proportionnelle à la valeur"}</p>}
    </div>
  );
}

function Tip({ h, layer, site }: { h: HoverInfo; layer: LayerInfo; site: boolean }) {
  const st = { left: Math.min(h.x + 16, innerWidth - 250), top: Math.min(h.y + 14, innerHeight - 130) };
  if (h.kind === "client" && h.client) { const c = h.client; return <div className="hover" style={st}><b>{tok(c.msisdn)}</b><span>{PRODUCT[c.product]}, segment {c.segment.toLowerCase()}</span><span>QoE {c.qoe === null ? "non évaluée" : num(c.qoe, 1)}, priorité {num(c.priority, 1)}</span></div>; }
  const r = h.row!;
  const qs = layer.id === "qos" && h.kind === "site";
  return (
    <div className="hover" style={st}><b>{r.name}</b>
      {r.v === null ? <span>Non évalué{layer.filters && r.n > 0 ? ` : ${num(r.n)} ${layer.n}, il en faut 10` : ""}</span> : qs ? <span>Score réseau {num(r.v, 1)} sur 100</span> : layer.id === "tech" && h.kind === "site" ? <span>{r.technos}</span> : <><span className="big">{unit(r.v, layer.unit)}</span><span>{num(r.hit)} {layer.hit} sur {num(r.n)} {layer.n}</span></>}
      {h.kind === "site" && r.qos != null && !qs && <span>Score réseau {num(r.qos, 1)}</span>}
      <em>{h.kind === "site" ? "Cliquer pour voir les clients du site" : "Cliquer pour descendre"}</em></div>);
}

export default function MapScreen() {
  const s = useStore(), { meta, layer: lid, m, filters, zone, go, up, set, openClient, compare, allSites } = s;
  const geo = useGeo();
  const layer = meta!.layers.find((l) => l.id === lid)!;
  const month = layer.periods.includes(m) ? m : layer.periods.includes(11) ? 11 : layer.periods.at(-1)!;
  const fp = filterParams(filters);
  const siteLevel = zone.level === "site", delegOf = zone.level === "deleg" ? zone.id : siteLevel ? siteHome[zone.id] : undefined;
  const { data: zi } = useApi<any>(siteLevel && !delegOf ? `/api/zone/site/${encodeURIComponent(zone.id)}` : null);
  if (siteLevel && !delegOf && zi?.id === zone.id && zi.site?.deleg) siteHome[zone.id] = zi.site.deleg;
  const deleg = delegOf ?? (siteLevel ? siteHome[zone.id] : undefined);
  const govId = zone.level === "gov" ? zone.id : deleg?.split(".")[0];
  const gov = useApi<MapData>(url("/api/map", { layer: lid, level: "gov", m: month, ...fp }));
  const del = useApi<MapData>(govId ? url("/api/map", { layer: lid, level: "deleg", parent: govId, m: month, ...fp }) : null);
  const par = deleg ?? (allSites ? govId ?? "" : null);
  const sit = useApi<MapData>(par !== null && par !== undefined ? url("/api/map", { layer: lid, level: "site", parent: par, m: month, ...fp }) : null);
  const cli = useApi<{ rows: CustomerRow[] }>(siteLevel ? url("/api/customers", { site: zone.id, evalue: 1, size: 350, ...fp }) : null);
  const sites = par !== null && par !== undefined && sit.data && (sit.data.parent ?? "") === par ? sit.data.zones : NONE;
  for (const z of sites) if (z.deleg) siteHome[z.id] = z.deleg;
  const [hov, setHov] = useState<HoverInfo | null>(null), [listHov, setListHov] = useState<string | null>(null);
  const flat = s.flat || !GL;
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape" && !/input|textarea|select/i.test((e.target as HTMLElement).tagName) && !document.querySelector("dialog[open]")) { useStore.getState().compare ? set({ compare: null }) : up(); } }; addEventListener("keydown", k); return () => removeEventListener("keydown", k); }, []);
  useEffect(() => setHov(null), [zone.id, lid]);
  const crumbs = useMemo(() => {
    const c = [{ level: "national", id: "tn", name: "Tunisie" }];
    if (geo && govId && geo.byId[govId]) c.push({ level: "gov", id: govId, name: geo.byId[govId].name });
    if (geo && deleg && geo.byId[deleg]) c.push({ level: "deleg", id: deleg, name: geo.byId[deleg].name });
    if (siteLevel) c.push({ level: "site", id: zone.id, name: zone.id });
    return c;
  }, [geo, govId, deleg, zone.id]);
  const shown = gov.data?.layer ?? layer;                       // couche réellement affichée : évite un mélange pendant le chargement
  const gz = gov.data?.zones ?? NONE, dz = govId && del.data?.parent === govId ? del.data.zones : NONE;
  const labels = useMemo(() => {
    const all = [...gz, ...dz], pick = (id?: string | null) => all.filter((z) => z.id === id);
    const src = deleg ? [] : (govId ? dz : gz).filter((z) => z.v !== null).slice(0, 4);
    const l = [...pick(hov?.kind === "zone" ? hov.id : listHov), ...pick(deleg), ...src.slice(0, 1), ...(govId ? [] : pick("tunis")), ...src.slice(1)];
    return l.filter((z, i) => l.findIndex((y) => y.id === z.id) === i).map((z) => ({ id: z.id, text: z.name, sub: unit(z.v, shown.unit) }));
  }, [gz, dz, govId, deleg, shown, hov?.id, listHov]);
  const missing = gov.data && !gov.data.available ? gov.data.reason : null;
  const common = { geo: geo!, layer: shown, zone, gov: gz, deleg: dz, sites, hover: hov?.id ?? listHov, onHover: setHov, onPick: (z: any) => go(z.level, z.id) };
  const next = siteLevel ? "Chaque point est un client du site, rangé par priorité. La spirale n'est pas une position géographique." : deleg ? "Choisir un site pour voir ses clients" : govId ? "Choisir une délégation" : "Choisir un gouvernorat pour descendre";
  return (
    <div className="mapscreen">
      <section className="stage" aria-label="Carte de la Tunisie">
        {gov.error ? <Failure msg={gov.error} retry={gov.retry} /> : !geo || !gov.data ? <div className="stage-msg"><span className="beat" />Chargement de la carte</div> : flat ? <Map2D {...common} /> :
          <Guard fallback={<Map2D {...common} />}><Suspense fallback={<div className="stage-msg"><span className="beat" />Chargement de la carte</div>}><Stage {...common} clients={siteLevel ? cli.data?.rows ?? NOC : NOC} onClient={openClient} labels={labels} /></Suspense></Guard>}
        <div className="stage-top">
          <nav className="crumbs" aria-label="Fil d'Ariane"><ol>{crumbs.map((c, i) => <li key={c.id}>{i > 0 && <ChevronRight size={15} aria-hidden />}<button aria-current={i === crumbs.length - 1 ? "location" : undefined} onClick={() => go(c.level as any, c.id)}>{c.name}</button></li>)}</ol><p>{missing ?? next}</p></nav>
        </div>
        <div className="layers" role="group" aria-label="Couche affichée">{meta!.layers.map((l) => <button key={l.id} aria-pressed={lid === l.id} title={`${l.title} : ${l.mesure}`} onClick={() => set({ layer: l.id })}>{l.label}</button>)}</div>
        <div className="stage-tools">
          <button aria-pressed={allSites} onClick={() => set({ allSites: !allSites })} title="Afficher tous les sites"><RadioTower size={18} aria-hidden /><span>Sites</span></button>
          <button aria-pressed={flat} disabled={!GL} onClick={() => set({ flat: !s.flat })} title={GL ? "Basculer entre relief 3D et plan 2D" : "La 3D n'est pas disponible sur cet appareil"}>{flat ? <Box size={18} aria-hidden /> : <MapIcon size={18} aria-hidden />}<span>{flat ? "Relief 3D" : "Plan 2D"}</span></button>
          {zone.level !== "national" && <button onClick={up} title="Remonter d'un niveau (Échap)"><Crosshair size={18} aria-hidden /><span>Remonter</span></button>}
        </div>
        <Legend layer={layer} site={!!deleg || allSites} flat={flat} />
        {gov.data?.filters_ignored && <p className="note-f">La couche {layer.label} ne dépend pas des filtres clients.</p>}
        <PulseLine layer={layer} months={meta!.months} />
        {hov && <Tip h={hov} layer={layer} site={hov.kind === "site"} />}
      </section>
      <aside className="sheet" aria-label="Fiche de la zone">
        {compare !== null ? <Compare govs={geo?.gov.map((g) => ({ id: g.id, name: g.name })) ?? []} /> : <ZoneSheet month={month} layer={layer} rows={deleg ? sites : govId ? dz : gz} total={deleg ? null : govId ? del.data?.total ?? null : gov.data?.total ?? null} onHover={setListHov} level={zone.level} clients={siteLevel ? cli.data?.rows ?? NOC : NOC} />}
      </aside>
    </div>
  );
}
const NONE: ZoneRow[] = [], NOC: CustomerRow[] = [];

function Compare({ govs }: { govs: { id: string; name: string }[] }) {
  const { zone, compare, set, filters, m, meta } = useStore();
  const here = zone.level === "national" ? { level: "gov", id: govs[0]?.id ?? "tunis" } : zone;
  const { data, error, loading, retry } = useApi<any>(compare ? url("/api/compare", { a: `${here.level}:${here.id}`, b: compare, m, ...filterParams(filters) }) : null);
  return (
    <div className="sheet-in">
      <div className="sheet-h"><h1>Comparer deux zones</h1><button className="icon" aria-label="Fermer la comparaison" onClick={() => set({ compare: null })}><X size={18} /></button></div>
      <label className="sel wide"><span>Comparer avec</span><select value={compare ?? ""} onChange={(e) => set({ compare: e.target.value })}><option value="">Choisir un gouvernorat</option>{govs.slice().sort((a, b) => a.name.localeCompare(b.name)).filter((g) => g.id !== here.id).map((g) => <option key={g.id} value={`gov:${g.id}`}>{g.name}</option>)}</select></label>
      {error ? <Failure msg={error} retry={retry} /> : !compare ? <p className="empty">Choisir la seconde zone. Les filtres et le mois de {meta!.months[m]} s'appliquent aux deux.</p> : data && !loading ? <>
        <table className="cmp"><thead><tr><th scope="col">{cap(data.mois)} 2026</th><th scope="col">{data.a.name}</th><th scope="col">{data.b.name}</th></tr></thead>
          <tbody>{data.rows.map((r: any) => <tr key={r.label}><th scope="row">{r.label}</th><td className={r.mieux === "a" ? "best" : ""}>{unit(r.a, r.unit, 2)}</td><td className={r.mieux === "b" ? "best" : ""}>{unit(r.b, r.unit, 2)}</td></tr>)}</tbody></table>
        <Hint>En gras : la zone la plus favorable sur ce critère.</Hint>
        <h2>Causes réseau principales</h2><div className="two">{(["a", "b"] as const).map((k) => <div key={k}><b>{data[k].name}</b>{data.causes[k].length ? data.causes[k].map((c: any) => <p key={c.id}>{c.label}, {pl(c.n, "site")}</p>) : <p>Aucune cause notable</p>}</div>)}</div>
        <p className="src">{data.source}</p></> : <p className="empty">Calcul en cours</p>}
    </div>
  );
}
