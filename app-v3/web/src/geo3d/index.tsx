import { MapboxOverlay } from "@deck.gl/mapbox";
import { ColumnLayer, GeoJsonLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import { Box, ChevronRight, Crosshair, Map as MapIcon, Pause, Play, Square } from "lucide-react";
import maplibre from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { url, useApi } from "../api";
import { cap, num, reduced } from "../fmt";
import { hasWebGL } from "../map/geo";
import ZoneSheet from "../map/ZoneSheet";
import { filterParams, siteHome, useStore, type Zone } from "../store";
import type { CustomerRow, MapData } from "../types";
import { Failure } from "../ui/bits";
import { breaks, GREY, METRICS, rowsOf, spread, stepOf, STEPS, useChurnRange, useIncidents, type MetricId, type Pt } from "./data";
import "./geo3d.css";

const STYLE = "https://tiles.openfreemap.org/styles/dark";
const BLANK: any = { version: 8, sources: {}, layers: [{ id: "background", type: "background", paint: { "background-color": "#0c0c0c" } }] };
const TN: [[number, number], [number, number]] = [[7.4, 30.9], [11.7, 37.4]];
const ORANGE: [number, number, number] = [255, 121, 0];
const FLAT = { depthCompare: "always", depthWriteEnabled: false } as const;
const NOC: CustomerRow[] = [];
type Box4 = [[number, number], [number, number]];
interface Hov { x: number; y: number; p: Pt; site: boolean }

function bounds(f: any): Box4 {
  let a = 180, b = 90, c = -180, d = -90;
  for (const p of f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates) for (const [x, y] of p[0]) { a = Math.min(a, x); b = Math.min(b, y); c = Math.max(c, x); d = Math.max(d, y); }
  return [[a, b], [c, d]];
}
/** Style du fond : repli sombre seulement après 8 s, puis nouveaux essais en arrière-plan ; le vrai fond remplace le repli dès qu'il arrive. */
let cached: any = null;
function useStyle(allowed: boolean) {
  const [s, set] = useState<{ style: any; ok: boolean } | null>(!allowed ? { style: BLANK, ok: false } : cached ? { style: cached, ok: true } : null);
  useEffect(() => {
    if (!allowed || cached) return;
    let dead = false;
    const ac = new AbortController(), late = setTimeout(() => set((x) => x ?? { style: BLANK, ok: false }), 8000);
    (async () => {
      for (let n = 0; !dead && !cached; n++) {
        try { const r = await fetch(STYLE, { signal: ac.signal, referrerPolicy: "no-referrer" }); if (r.ok) { cached = await r.json(); if (!dead) set({ style: cached, ok: true }); break; } } catch { /* réseau indisponible : nouvel essai */ }
        await new Promise((r) => setTimeout(r, Math.min(15000, 800 * 2 ** n)));
      }
    })();
    return () => { dead = true; clearTimeout(late); ac.abort(); };
  }, [allowed]);
  return s;
}

export default function Geo3D() {
  return hasWebGL() ? <Screen /> : <div className="mapscreen"><section className="stage"><Failure msg="La carte 3D demande WebGL, absent de cet appareil. La vue Carte reste disponible en plan 2D." /></section></div>;
}

function Screen() {
  const { meta, zone, filters, compare, openClient, flat } = useStore();
  const [mid, setMid] = useState<MetricId>("alerte"), [month, setMonth] = useState(10), [play, setPlay] = useState(false), [tour, setTour] = useState(false);
  const [hov, setHov] = useState<Hov | null>(null), [listHov, setListHov] = useState<string | null>(null);
  const [map, setMap] = useState<maplibre.Map | null>(null);
  const bg = useStyle(meta?.tiles !== false), tiles = bg?.ok ?? true;
  const box = useRef<HTMLDivElement>(null), over = useRef<MapboxOverlay | null>(null), before = useRef<string | undefined>(undefined);
  const k = METRICS.find((x) => x.id === mid)!, m = mid === "ecart" ? month : k.m, fp = filterParams(filters);
  const pick = useCallback((z: Zone) => useStore.setState({ zone: z, compare: null }), []);

  // ---- la fiche et la recherche restent sur cet écran tant qu'il est affiché
  useEffect(() => { const go = useStore.getState().go; useStore.setState({ go: (level, id) => pick({ level, id }) }); return () => useStore.setState({ go }); }, []);
  useEffect(() => { if (compare !== null) useStore.setState({ screen: "carte" }); }, [compare]);

  // ---- données
  const geoG = useApi<any>("/api/geo/gouvernorats"), geoD = useApi<any>(zone.level === "deleg" ? "/api/geo/delegations" : null);
  const siteInfo = useApi<any>(zone.level === "site" && !siteHome[zone.id] ? `/api/zone/site/${encodeURIComponent(zone.id)}` : null);
  if (siteInfo.data?.site?.deleg) siteHome[siteInfo.data.id] = siteInfo.data.site.deleg;
  const govId = zone.level === "gov" ? zone.id : zone.level === "deleg" ? zone.id.split(".")[0] : zone.level === "site" ? siteHome[zone.id]?.split(".")[0] : undefined;
  const gov = useApi<MapData>(url("/api/map", { layer: k.layer, level: "gov", m, ...fp }));
  const del = useApi<MapData>(govId ? url("/api/map", { layer: k.layer, level: "deleg", parent: govId, m, ...fp }) : null);
  const sit = useApi<MapData>(govId ? url("/api/map", { layer: k.layer, level: "site", parent: govId, m, ...fp }) : null);
  const cli = useApi<{ rows: CustomerRow[] }>(zone.level === "site" ? url("/api/customers", { site: zone.id, evalue: 1, size: 350, ...fp }) : null);
  const feats: any[] = geoG.data?.features ?? [];
  const inc = useIncidents(mid === "incidents", useMemo(() => feats.map((f) => f.properties.id), [geoG.data]));
  const okG = gov.data?.layer.id === k.layer, nat = okG ? gov.data!.total?.v : null;
  const gp = useMemo(() => (okG ? rowsOf(k, gov.data, nat, inc) : []), [gov.data, k, inc, okG]);
  const sitesAll = useMemo(() => (govId && sit.data?.parent === govId && sit.data.layer.id === k.layer ? spread(rowsOf(k, sit.data, nat, {})) : []), [sit.data, k, nat, govId]);
  for (const z of sitesAll) if (z.deleg) siteHome[z.id] = z.deleg;
  const deep = !!govId, sites = useMemo(() => (zone.level === "deleg" ? sitesAll.filter((z) => z.deleg === zone.id) : sitesAll), [sitesAll, zone.id]);
  const sel = zone.level === "site" ? sitesAll.find((z) => z.id === zone.id) : undefined;
  const all = useChurnRange(mid === "ecart", fp), brG = useMemo(() => breaks(mid === "ecart" && all.length ? all : gp.map((z) => z.v)), [gp, all, mid]), brS = useMemo(() => breaks(sitesAll.map((z) => z.v)), [sitesAll]);
  const byG = useMemo(() => Object.fromEntries(gp.map((z) => [z.id, z])), [gp]);
  const centre = useMemo(() => Object.fromEntries(feats.map((f) => [f.properties.id, f.properties.c as [number, number]])), [geoG.data]);
  const nameG = (id?: string) => feats.find((f) => f.properties.id === id)?.properties.name ?? "";

  // ---- carte : une seule instance, détruite au démontage
  useEffect(() => {
    if (!bg) return;
    const { style, ok } = bg;
    let dead = false, mp: maplibre.Map | null = null;
    {
      if (!box.current) return;
      before.current = undefined;
      mp = new maplibre.Map({ container: box.current, style, transformRequest: (u) => ({ url: u, referrerPolicy: "no-referrer" }), bounds: TN, fitBoundsOptions: { padding: 30 }, pitch: 0, maxPitch: 70, minZoom: 4.5, maxZoom: 17.5, attributionControl: false, canvasContextAttributes: { antialias: true } });
      mp.touchZoomRotate.enableRotation();
      mp.on("error", () => { /* tuile indisponible : le fond sombre et nos contours restent affichés */ });
      mp.once("style.load", () => {
        if (dead || !mp) return;
        if (ok) {
          before.current = mp.getStyle().layers.find((l) => l.type === "symbol" && l.id.startsWith("place"))?.id;
          for (const l of mp.getStyle().layers) if (l.type === "symbol" && l.id.startsWith("place")) mp.setLayoutProperty(l.id, "text-field", ["coalesce", ["get", "name:fr"], ["get", "name:latin"], ["get", "name"]]);
          mp.addLayer({ id: "g3-bati", type: "fill-extrusion", source: "openmaptiles", "source-layer": "building", minzoom: 13, paint: { "fill-extrusion-color": "#4b4b4b", "fill-extrusion-height": ["coalesce", ["get", "render_height"], 6], "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0], "fill-extrusion-opacity": 0.85 } }, before.current);
        }
        over.current = new MapboxOverlay({ interleaved: true, layers: [] });
        mp.addControl(over.current as any);
        setMap(mp);
      });
    }
    return () => { dead = true; over.current = null; setMap(null); mp?.remove(); };
  }, [bg]);

  // ---- caméra
  const pad = () => { const w = box.current?.clientWidth ?? 900; return w < 700 ? { top: 80, bottom: 190, left: 20, right: 20 } : { top: 70, bottom: 50, left: 150, right: 40 }; };
  const selKey = sel ? sel.pos.join() : "", geoKey = !!geoG.data && (zone.level !== "deleg" || !!geoD.data);
  useEffect(() => {
    if (!map || !geoKey) return;
    const calm = reduced(), tilt = flat ? 0 : 48;
    if (zone.level === "site") { if (sel) { const c = { center: sel.pos, zoom: 15.2, pitch: flat ? 0 : 62, bearing: flat ? 0 : 130 }; calm ? map.jumpTo(c) : map.flyTo({ ...c, duration: 4200, essential: true }); } return; }
    const f = zone.level === "gov" ? feats.find((x) => x.properties.id === zone.id) : zone.level === "deleg" ? geoD.data.features.find((x: any) => x.properties.id === zone.id) : null;
    map.fitBounds(f ? bounds(f) : TN, { padding: pad(), pitch: f ? tilt + (flat ? 0 : 4) : tilt, bearing: flat ? 0 : f ? 18 : -12, duration: calm ? 0 : 1900, essential: true });
  }, [map, zone.level, zone.id, selKey, flat, geoKey]);

  // ---- couches deck.gl
  const layers = useCallback((t: number) => {
    const id = before.current, hv = hov?.p.id ?? listHov, site = zone.level === "site", lit = { ambient: 0.55, diffuse: 0.6, shininess: 20 };
    const col = (p: Pt | undefined, br: number[], a = 255): [number, number, number, number] => { const i = p ? stepOf(p.v, br, k.low) : -1; return [...(i < 0 ? GREY : STEPS[i]), a] as any; };
    const high = (rows: Pt[], max: number) => { const v = (rows === gp && k.id === "ecart" && all.length ? all : rows.map((r) => r.v)).filter((x): x is number => x !== null), a = Math.min(...v), b = Math.max(...v); return (p: Pt) => (p.v === null ? max * 0.03 : max * (0.08 + 0.92 * (k.low ? (b - p.v) / (b - a || 1) : (p.v - a) / (b - a || 1)))); };
    const onHover = (s: boolean) => (i: any) => { const p = i.object ? (i.object.properties ? byG[i.object.properties.id] ?? { id: i.object.properties.id, name: i.object.properties.name, v: null, n: 0, unit: "clients" } : i.object) : null; setHov(p ? { x: i.x, y: i.y, p, site: s } : null); };
    const bb = deep ? bounds(feats.find((f) => f.properties.id === govId) ?? feats[0]) : TN, ext = (bb[1][0] - bb[0][0]) * 90000 * (zone.level === "deleg" ? 0.4 : 1);
    const hg = high(gp, 110000), hs = high(sites, Math.max(2600, ext * 0.16)), cols = gp.filter((p) => centre[p.id]);
    const wide = Math.max(190, Math.min(950, ext / 110));
    const top = flat ? [] : cols.filter((p) => p.v !== null).sort((a, b) => hg(b) - hg(a)).reduce<Pt[]>((l, p) => (l.length < 5 && l.every((o) => Math.hypot(centre[o.id][0] - centre[p.id][0], centre[o.id][1] - centre[p.id][1]) > 0.55) ? [...l, p] : l), []);
    const ph = (i: number) => (reduced() ? (i + 1) / 4 : (t / 2600 + i / 3) % 1);
    return [
      new GeoJsonLayer({ id: "g3-gov", data: geoG.data, beforeId: id, pickable: !site, stroked: true, filled: true, lineWidthUnits: "pixels", parameters: FLAT,
        getFillColor: (f: any) => { const g = f.properties.id; return col(byG[g], brG, site ? 0 : deep ? (g === govId ? 26 : 70) : hv === g ? 215 : flat ? 190 : 120); },
        getLineColor: (f: any) => (f.properties.id === govId || f.properties.id === hv ? [255, 255, 255, site ? 60 : 255] : [0, 0, 0, 200]), getLineWidth: (f: any) => (f.properties.id === govId || f.properties.id === hv ? 2 : 1),
        onHover: onHover(false), onClick: (i: any) => { if (i.object) pick({ level: "gov", id: i.object.properties.id }); return true; }, updateTriggers: { getFillColor: [byG, brG, k.id, govId, site, hv, flat], getLineColor: [govId, hv, site], getLineWidth: [govId, hv] } } as any),
      !deep && !flat && new ColumnLayer({ id: "g3-col", data: cols, pickable: true, radius: 7200, diskResolution: 4, angle: 45, extruded: true, material: lit, getPosition: (p: Pt) => centre[p.id], getElevation: hg, getFillColor: (p: Pt) => (hv === p.id ? [255, 255, 255, 255] : col(p, brG)),
        onHover: onHover(false), onClick: (i: any) => { if (i.object) pick({ level: "gov", id: i.object.id }); return true; }, transitions: reduced() ? undefined : { getElevation: 500, getFillColor: 300 }, updateTriggers: { getElevation: [gp, all, k.id], getFillColor: [brG, k.id, hv], getPosition: [centre] } } as any),
      !deep && top.length > 0 && new TextLayer({ id: "g3-txt", data: top, getPosition: (p: Pt) => [...centre[p.id], hg(p) + 6000] as any, getText: (p: Pt) => `${p.name}  ${k.fmt(p.v!)}`, getSize: 13, fontFamily: "Archivo Variable, Archivo, sans-serif", fontWeight: 700, characterSet: "auto", getColor: [255, 255, 255], background: true, getBackgroundColor: [0, 0, 0, 225], backgroundPadding: [7, 4], getPixelOffset: [0, -12], parameters: FLAT, updateTriggers: { getPosition: [gp, k.id], getText: [gp, k.id] } } as any),
      deep && !flat && !site && new ColumnLayer({ id: "g3-site", data: sites, pickable: true, radius: wide, diskResolution: 12, extruded: true, material: lit, getPosition: (p: any) => p.pos, getElevation: hs, getFillColor: (p: Pt) => (hv === p.id ? [255, 255, 255, 255] : col(p, brS)),
        onHover: onHover(true), onClick: (i: any) => { if (i.object) pick({ level: "site", id: i.object.id }); return true; }, updateTriggers: { getElevation: [sites, k.id], getFillColor: [brS, k.id, hv] } } as any),
      deep && (flat || site) && new ScatterplotLayer({ id: "g3-pt", data: sites, beforeId: id, pickable: true, stroked: true, radiusUnits: "pixels", lineWidthUnits: "pixels", parameters: FLAT, getPosition: (p: any) => p.pos, getRadius: (p: Pt) => (p.id === zone.id ? 9 : 6), getFillColor: (p: Pt) => (hv === p.id ? [255, 255, 255, 255] : col(p, brS)), getLineColor: (p: Pt) => (p.id === zone.id ? [255, 255, 255] : [0, 0, 0]), getLineWidth: 1.5,
        onHover: onHover(true), onClick: (i: any) => { if (i.object) pick({ level: "site", id: i.object.id }); return true; }, updateTriggers: { getRadius: zone.id, getFillColor: [brS, k.id, hv], getLineColor: zone.id } } as any),
      sel && new ScatterplotLayer({ id: "g3-ring", data: [0, 1, 2], beforeId: id, filled: false, stroked: true, lineWidthUnits: "pixels", getLineWidth: 2.5, parameters: FLAT, getPosition: () => sel.pos, getRadius: (i: number) => 30 + 330 * ph(i), getLineColor: (i: number) => [...ORANGE, 255 * (1 - ph(i) * 0.9)] as any, updateTriggers: { getRadius: t, getLineColor: t, getPosition: sel.id } } as any),
      sel && !flat && new ColumnLayer({ id: "g3-halo", data: [sel], radius: 22, diskResolution: 24, extruded: true, material: false, getPosition: (p: any) => p.pos, getElevation: 620, getFillColor: [...ORANGE, 60], parameters: { depthWriteEnabled: false } } as any),
      sel && !flat && new ColumnLayer({ id: "g3-beam", data: [sel], radius: 6, diskResolution: 16, extruded: true, material: false, getPosition: (p: any) => p.pos, getElevation: 700, getFillColor: [255, 214, 170, 235] } as any),
    ].filter(Boolean) as any[];
  }, [geoG.data, gp, all, sites, brG, brS, byG, centre, k, zone, govId, deep, flat, sel, hov?.p.id, listHov]);
  useEffect(() => {
    if (!map || !geoG.data) return;
    let raf = 0;
    const draw = (t: number) => { over.current?.setProps({ layers: layers(t) }); if (sel && !reduced()) raf = requestAnimationFrame(draw); };
    draw(performance.now());
    return () => cancelAnimationFrame(raf);
  }, [map, layers]);
  useEffect(() => setHov(null), [zone.id, mid]);

  // ---- relecture mensuelle du churn
  useEffect(() => { if (!play) return; const t = setInterval(() => setMonth((x) => (x >= 10 ? 2 : x + 1)), 1300); return () => clearInterval(t); }, [play]);
  useEffect(() => { if (mid !== "ecart") setPlay(false); }, [mid]);

  // ---- visite guidée : cinq gouvernorats les plus défavorables, arrêt à la première interaction
  const worst = useRef<string[]>([]);
  worst.current = gp.filter((p) => p.v !== null).sort((a, b) => (k.low ? a.v! - b.v! : b.v! - a.v!)).slice(0, 5).map((p) => p.id);
  useEffect(() => {
    if (!tour || !map) return;
    const ids = worst.current; let i = 0, spin = 0;
    const step = () => {
      const id = i < ids.length ? ids[i] : null; i = (i + 1) % (ids.length + 1);
      pick(id ? { level: "gov", id } : { level: "national", id: "tn" });
      if (!reduced()) spin = window.setTimeout(() => map.easeTo({ bearing: map.getBearing() + 40, duration: 4200, easing: (x) => x, essential: true }), 2100);
    };
    step();
    const t = setInterval(step, 6400);
    const stop = (e: Event) => { if (!(e.target as HTMLElement)?.closest?.("[data-tour]")) setTour(false); };
    const ev = ["pointerdown", "wheel", "keydown", "touchstart"];
    ev.forEach((n) => addEventListener(n, stop, { capture: true, passive: true }));
    return () => { clearInterval(t); clearTimeout(spin); map.stop(); ev.forEach((n) => removeEventListener(n, stop, { capture: true })); };
  }, [tour, map]);

  const up = () => pick(zone.level === "national" || zone.level === "gov" || !govId ? { level: "national", id: "tn" } : { level: "gov", id: govId });
  useEffect(() => { const h = (e: KeyboardEvent) => { if (e.key === "Escape" && !/input|textarea|select/i.test((e.target as HTMLElement).tagName) && !document.querySelector("dialog[open]")) up(); }; addEventListener("keydown", h); return () => removeEventListener("keydown", h); });

  const crumbs: { z: Zone; name: string }[] = [{ z: { level: "national", id: "tn" }, name: "Tunisie" }];
  if (govId) crumbs.push({ z: { level: "gov", id: govId }, name: nameG(govId) });
  if (zone.level === "deleg") crumbs.push({ z: zone, name: geoD.data?.features.find((f: any) => f.properties.id === zone.id)?.properties.name ?? "" });
  if (zone.level === "site") crumbs.push({ z: zone, name: zone.id });
  const br = deep ? brS : brG, ord = br.length === 1 ? [2] : k.low ? [4, 3, 2, 1, 0] : [0, 1, 2, 3, 4], noSite = deep && mid === "incidents";
  const range = (i: number) => (br.length === 1 ? `${k.tick(br[0])} environ` : i === 0 ? `moins de ${k.tick(br[0])}` : i === 4 ? `${k.tick(br[3])} et plus` : `${k.tick(br[i - 1])} à ${k.tick(br[i])}`);
  const hint = zone.level === "site" ? "Position approximative, arrondie à 1 km environ. Clients du site dans la fiche." : deep ? "Choisir un site. Positions approximatives, sites confondus écartés." : "Choisir un gouvernorat pour descendre";
  const layerInfo = gov.data?.layer ?? meta!.layers.find((l) => l.id === k.layer)!;
  return (
    <div className="mapscreen g3">
      <section className="stage" aria-label="Carte 3D de la Tunisie">
        <div ref={box} className="g3-map" />
        {(gov.error || geoG.error) && <Failure msg={(gov.error || geoG.error)!} retry={gov.error ? gov.retry : geoG.retry} />}
        {!map && <div className="stage-msg"><span className="beat" />Chargement de la carte</div>}
        <div className="stage-top"><nav className="crumbs" aria-label="Fil d'Ariane"><ol>{crumbs.map((c, i) => <li key={c.z.id}>{i > 0 && <ChevronRight size={15} aria-hidden />}<button aria-current={i === crumbs.length - 1 ? "location" : undefined} onClick={() => pick(c.z)}>{c.name}</button></li>)}</ol><p>{hint}</p></nav></div>
        <div className="layers" role="group" aria-label="Indicateur affiché">{METRICS.map((x) => <button key={x.id} aria-pressed={x.id === mid} title={x.title} onClick={() => setMid(x.id)}>{x.label}</button>)}</div>
        <div className="stage-tools">
          <button aria-pressed={flat} onClick={() => useStore.setState({ flat: !flat })} title="Basculer entre relief 3D et plan 2D">{flat ? <Box size={18} aria-hidden /> : <MapIcon size={18} aria-hidden />}<span>{flat ? "Relief 3D" : "Plan 2D"}</span></button>
          <button data-tour aria-pressed={tour} disabled={!gp.length} onClick={() => setTour(!tour)} title="Parcourir les cinq gouvernorats les plus défavorables">{tour ? <Square size={18} aria-hidden /> : <Play size={18} aria-hidden />}<span>{tour ? "Arrêter" : "Visite"}</span></button>
          {zone.level !== "national" && <button onClick={up} title="Remonter d'un niveau (Échap)"><Crosshair size={18} aria-hidden /><span>Remonter</span></button>}
        </div>
        <div className="g3-legend">
          <b>{k.title}</b><em>{deep ? "Par site" : "Par gouvernorat"}{mid === "ecart" ? `, ${meta!.months[month]} 2026, en points` : ""}</em>
          <ul>{!noSite && br.length > 0 && ord.map((i) => <li key={i}><i style={{ background: `rgb(${STEPS[k.low ? 4 - i : i]})` }} />{range(i)}</li>)}<li><i style={{ background: `rgb(${GREY})` }} />Non évalué</li></ul>
        </div>
        {mid === "ecart" && <div className="g3-replay"><button aria-label={play ? "Mettre en pause" : "Rejouer les mois"} onClick={() => setPlay(!play)}>{play ? <Pause size={17} /> : <Play size={17} />}</button><input type="range" min={2} max={10} value={month} aria-label="Mois" aria-valuetext={meta!.months[month]} onChange={(e) => { setPlay(false); setMonth(Number(e.target.value)); }} /><b>{cap(meta!.months[month])}</b></div>}
        <p className="g3-attr">{tiles ? <>© <a href="https://openfreemap.org" target="_blank" rel="noreferrer">OpenFreeMap</a> © OpenMapTiles © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a></> : "Fond de carte indisponible, contours © OpenStreetMap"}</p>
        {hov && <div className="hover g3-tip" style={{ left: Math.min(hov.x + 14, (box.current?.clientWidth ?? 900) - 230), top: hov.y + 14 }}><b>{hov.p.name}</b>
          {hov.p.v === null ? <span>Non évalué{hov.p.n > 0 && hov.p.n < 10 && k.layer !== "qos" ? ` : ${num(hov.p.n)} clients, il en faut 10` : ""}</span> : <><span className="big">{k.fmt(hov.p.v)}</span><span>{cap(mid === "ecart" ? `churn de ${num(hov.p.v + (nat ?? 0), 1)} %, national ${num(nat, 1)} %` : hov.site && mid === "qos" ? "score réseau du site" : k.what)}</span></>}
          <em>{hov.site ? "Position approximative" : "Cliquer pour descendre"}</em></div>}
      </section>
      <aside className="sheet" aria-label="Fiche de la zone"><ZoneSheet month={m} layer={layerInfo} rows={zone.level === "deleg" ? (sit.data?.zones ?? []).filter((z) => z.deleg === zone.id) : govId ? (del.data?.parent === govId ? del.data.zones : []) : gov.data?.zones ?? []} total={zone.level === "deleg" ? null : govId ? del.data?.total ?? null : gov.data?.total ?? null} onHover={setListHov} level={zone.level} clients={zone.level === "site" ? cli.data?.rows ?? NOC : NOC} /></aside>
    </div>
  );
}
