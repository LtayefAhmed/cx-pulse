import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { MapControls } from "@react-three/drei";
import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import * as THREE from "three";
import { colorOf, NE, posOf, reduced, gravColor } from "../fmt";
import { px, py, type Feat, type Geo } from "../map/geo";
import type { Zone } from "../store";
import type { CustomerRow, LayerInfo, ZoneRow } from "../types";

export interface StageProps {
  geo: Geo; layer: LayerInfo; zone: Zone; gov: ZoneRow[]; deleg: ZoneRow[]; sites: ZoneRow[]; clients: CustomerRow[];
  onPick: (z: Zone) => void; onClient: (id: string) => void; onHover: (h: HoverInfo | null) => void; hover: string | null; labels: { id: string; text: string; sub: string }[];
}
export interface HoverInfo { kind: "zone" | "site" | "client"; id: string; x: number; y: number; row?: ZoneRow; client?: CustomerRow }

const FLAT = 0.07;
const damp = THREE.MathUtils.damp;

function buildGeometry(f: Feat) {
  const shapes = f.rings.map((poly) => {
    const s = new THREE.Shape(poly[0].map(([x, y]) => new THREE.Vector2(x, y)));
    for (const h of poly.slice(1)) s.holes.push(new THREE.Path(h.map(([x, y]) => new THREE.Vector2(x, y))));
    return s;
  });
  const g = new THREE.ExtrudeGeometry(shapes, { depth: 1, bevelEnabled: false, curveSegments: 1 });
  g.rotateX(-Math.PI / 2);
  // dégradé vertical sur les flancs : la base se perd dans l'ombre, l'arête reste lisible
  const pos = g.getAttribute("position"), nor = g.getAttribute("normal"), col = new Float32Array(pos.count * 3);
  for (let i = 0; i < pos.count; i++) { const k = Math.abs(nor.getY(i)) > 0.5 ? 1 : 0.16 + 0.62 * pos.getY(i); col[i * 3] = col[i * 3 + 1] = col[i * 3 + 2] = k; }
  g.setAttribute("color", new THREE.BufferAttribute(col, 3));
  const pts: number[] = [];
  for (const poly of f.rings) for (const r of poly) for (let i = 0; i < r.length - 1; i++) pts.push(r[i][0], 1.002, -r[i][1], r[i + 1][0], 1.002, -r[i + 1][1]);
  const e = new THREE.BufferGeometry();
  e.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  return { g, e };
}
const geoCache = new Map<string, ReturnType<typeof buildGeometry>>();
const geometryOf = (f: Feat) => { let x = geoCache.get(f.id); if (!x) geoCache.set(f.id, (x = buildGeometry(f))); return x; };

/** Une zone extrudée : hauteur et couleur suivent la valeur, avec une transition amortie. */
function Block({ f, h, color, dim, hot, selected, delay, onClick, onMove, onOut, interactive }: {
  f: Feat; h: number; color: string; dim: boolean; hot: boolean; selected: boolean; delay: number; interactive: boolean; onClick: () => void; onMove: (e: any) => void; onOut: () => void;
}) {
  const grp = useRef<THREE.Group>(null!), top = useRef<THREE.MeshStandardMaterial>(null!), side = useRef<THREE.MeshStandardMaterial>(null!), line = useRef<THREE.LineBasicMaterial>(null!);
  const { g, e } = useMemo(() => geometryOf(f), [f]);
  const t0 = useRef(reduced() ? -10 : -1);
  const tgt = useMemo(() => { const c = new THREE.Color(color); if (dim) c.lerp(new THREE.Color("#0b0b0b"), 0.87); return c; }, [color, dim]);
  const still = useRef(false);
  useEffect(() => { still.current = false; }, [h, tgt, hot, selected]);
  const inval = useThree((s) => s.invalidate);
  useFrame((st, dt) => {
    if (still.current) return;
    if (t0.current === -1) t0.current = st.clock.elapsedTime;
    if (!intro.skip && st.clock.elapsedTime - t0.current < delay) { inval(); return; }
    const k = reduced() || (intro.skip && !intro.done) ? 100 : 6.5, want = h + (hot && !dim ? 0.06 : 0);
    const s = grp.current.scale;
    s.y = damp(s.y, want, k, Math.min(dt, 0.05));
    top.current.color.lerp(tgt, reduced() ? 1 : 1 - Math.exp(-7 * Math.min(dt, 0.05)));
    side.current.color.copy(top.current.color);
    top.current.emissive.copy(top.current.color); top.current.emissiveIntensity = damp(top.current.emissiveIntensity, hot && !dim ? 0.35 : 0, 10, dt);
    if (Math.abs(s.y - want) < 0.0006 && Math.abs(top.current.color.r - tgt.r) + Math.abs(top.current.color.g - tgt.g) < 0.004) still.current = true;
    else inval();
  });
  return (
    <group ref={grp} scale={[1, 0.001, 1]}>
      <mesh geometry={g} castShadow receiveShadow onClick={(ev) => { if (!interactive || ev.delta > 5) return; ev.stopPropagation(); onClick(); }} onPointerMove={interactive ? onMove : undefined} onPointerOut={interactive ? onOut : undefined}>
        <meshStandardMaterial ref={top} attach="material-0" color="#1a1a1a" roughness={0.9} metalness={0} vertexColors />
        <meshStandardMaterial ref={side} attach="material-1" color="#111" roughness={1} metalness={0} vertexColors />
      </mesh>
      <lineSegments geometry={e}>
        <lineBasicMaterial ref={line} color={selected ? "#ffffff" : hot && !dim ? "#ffffff" : dim ? "#2c2c2c" : "#000000"} transparent opacity={selected || hot ? 1 : dim ? 0.9 : 0.55} />
      </lineSegments>
    </group>
  );
}

const M = new THREE.Matrix4(), Q = new THREE.Quaternion(), V = new THREE.Vector3(), SC = new THREE.Vector3(), C = new THREE.Color();

/** Sites en colonnes instanciées ; la hauteur suit la même échelle que la couleur. */
function Sites({ rows, layer, base, radius, tall, selected, hot, onPick, onHover }: { tall: number; rows: ZoneRow[]; layer: LayerInfo; base: (r: ZoneRow) => number; radius: number; selected: string | null; hot: string | null; onPick: (id: string) => void; onHover: StageProps["onHover"] }) {
  const ref = useRef<THREE.InstancedMesh>(null!);
  const grow = useRef(0), dirty = useRef(true);
  const inval = useThree((s) => s.invalidate);
  const geo = useMemo(() => { const g = new THREE.CylinderGeometry(1, 1, 1, 10, 1); g.translate(0, 0.5, 0); return g; }, []);
  const key = rows.length + (rows[0]?.id ?? "") + layer.id;
  useEffect(() => { grow.current = reduced() ? 1 : 0; dirty.current = true; inval(); }, [key]);
  useEffect(() => { dirty.current = true; inval(); }, [rows, selected, hot, radius, layer]);
  useFrame((_, dt) => {
    if (!ref.current || (!dirty.current && grow.current >= 1)) return;
    grow.current = Math.min(1, grow.current + dt * 1.6);
    const ease = 1 - Math.pow(1 - grow.current, 4);
    rows.forEach((r, i) => {
      const p = r.v === null ? 0 : posOf(layer, r.v, true);
      const on = r.id === selected || r.id === hot;
      const rad = radius * (on ? 1.7 : 1) * (r.v === null ? 0.7 : 1);
      V.set(px(r.lon!), base(r), -py(r.lat!));
      SC.set(rad, (0.03 + (r.v === null ? 0.02 : 0.1 + p * 0.9) * tall) * ease + 0.001, rad);
      ref.current.setMatrixAt(i, M.compose(V, Q, SC));
      ref.current.setColorAt(i, C.set(r.id === hot ? "#ffffff" : r.v === null ? "#8a8a8a" : colorOf(layer, r.v, true)));
    });
    ref.current.count = rows.length;
    ref.current.instanceMatrix.needsUpdate = true;
    if (ref.current.instanceColor) ref.current.instanceColor.needsUpdate = true;
    ref.current.computeBoundingSphere();
    dirty.current = false;
    if (grow.current < 1) inval();
  });
  if (!rows.length) return null;
  return (
    <instancedMesh key={Math.ceil(rows.length / 500)} ref={ref} args={[geo, undefined, Math.ceil(rows.length / 500) * 500]} castShadow={rows.length < 600}
      onClick={(e) => { if (e.delta > 5 || e.instanceId === undefined) return; e.stopPropagation(); onPick(rows[e.instanceId].id); }}
      onPointerMove={(e) => { if (e.instanceId === undefined || !rows[e.instanceId]) return; e.stopPropagation(); const r = rows[e.instanceId]; onHover({ kind: "site", id: r.id, x: e.clientX, y: e.clientY, row: r }); }}
      onPointerOut={() => onHover(null)}>
      <meshStandardMaterial roughness={0.5} metalness={0.05} />
    </instancedMesh>
  );
}

/** Clients d'un site : spirale ordonnée par priorité. Disposition de lecture, pas une position géographique. */
function Swarm({ rows, at, y, onClient, onHover, hot }: { rows: CustomerRow[]; at: [number, number]; y: number; onClient: (id: string) => void; onHover: StageProps["onHover"]; hot: string | null }) {
  const ref = useRef<THREE.InstancedMesh>(null!), t = useRef(0), dirty = useRef(true);
  const inval = useThree((s) => s.invalidate);
  const geo = useMemo(() => new THREE.SphereGeometry(1, 14, 10), []);
  useEffect(() => { t.current = reduced() ? 1 : 0; dirty.current = true; inval(); }, [rows]);
  useEffect(() => { dirty.current = true; inval(); }, [hot]);
  useFrame((_, dt) => {
    if (!ref.current || (!dirty.current && t.current >= 1)) return;
    t.current = Math.min(1, t.current + dt * 0.9);
    rows.forEach((r, i) => {
      const k = Math.min(1, Math.max(0, t.current * 1.6 - (i / rows.length) * 0.6)), e = 1 - Math.pow(1 - k, 4);
      const a = i * 2.39996, d = (0.055 + 0.0135 * Math.sqrt(i + 1)) * (0.2 + 0.8 * e), s = (hot === r.msisdn ? 0.0085 : 0.0052) * e + 1e-5;
      V.set(at[0] + Math.cos(a) * d, y + 0.02 + (r.priority ?? 0) * 0.0006 * e, -at[1] + Math.sin(a) * d);
      ref.current.setMatrixAt(i, M.compose(V, Q, SC.set(s, s, s)));
      ref.current.setColorAt(i, C.set(hot === r.msisdn ? "#ffffff" : gravColor(r.g_qoe)));
    });
    ref.current.count = rows.length;
    ref.current.instanceMatrix.needsUpdate = true;
    if (ref.current.instanceColor) ref.current.instanceColor.needsUpdate = true;
    ref.current.computeBoundingSphere();
    dirty.current = false;
    if (t.current < 1) inval();
  });
  if (!rows.length) return null;
  return (
    <instancedMesh ref={ref} args={[geo, undefined, 400]} onClick={(e) => { if (e.delta > 5 || e.instanceId === undefined) return; e.stopPropagation(); onClient(rows[e.instanceId].msisdn); }}
      onPointerMove={(e) => { if (e.instanceId === undefined || !rows[e.instanceId]) return; e.stopPropagation(); const r = rows[e.instanceId]; onHover({ kind: "client", id: r.msisdn, x: e.clientX, y: e.clientY, client: r }); }} onPointerOut={() => onHover(null)}>
      <meshStandardMaterial roughness={0.4} emissiveIntensity={0.2} />
    </instancedMesh>
  );
}

/** Onde au pied de la sélection : le « pulse » de la marque, une seule à la fois. */
function Pulse({ at, r }: { at: [number, number, number]; r: number }) {
  const a = useRef<THREE.Mesh>(null!), m = useRef<THREE.MeshBasicMaterial>(null!);
  const inval = useThree((s) => s.invalidate);
  useFrame((s) => {
    if (reduced()) return;
    const t = (s.clock.elapsedTime % 2.2) / 2.2;
    a.current.scale.setScalar(r * (0.4 + 1.9 * (1 - Math.pow(1 - t, 3)))); m.current.opacity = 0.75 * (1 - t);
    inval();
  });
  return (
    <mesh ref={a} position={at} rotation={[-Math.PI / 2, 0, 0]} scale={r}>
      <ringGeometry args={[0.93, 1, 72]} />
      <meshBasicMaterial ref={m} color="#ff7900" transparent opacity={0.7} depthWrite={false} side={THREE.DoubleSide} />
    </mesh>
  );
}

function Graticule() {
  const g = useMemo(() => {
    const p: number[] = [];
    for (let lon = 5; lon <= 15; lon++) p.push(px(lon), 0, -py(28), px(lon), 0, -py(40));
    for (let lat = 28; lat <= 40; lat++) p.push(px(5), 0, -py(lat), px(15), 0, -py(lat));
    const b = new THREE.BufferGeometry(); b.setAttribute("position", new THREE.Float32BufferAttribute(p, 3)); return b;
  }, []);
  return <lineSegments geometry={g} position={[0, -0.03, 0]}><lineBasicMaterial color="#242424" /></lineSegments>;
}

/** Ouverture : passe à vrai dès qu'une touche, un clic ou la molette interrompt l'animation d'entrée. */
const intro = { skip: false, done: false };

/** Vol de caméra vers la zone choisie. Le sujet est cadré exactement dans la zone libre de la scène (hors titre, couches, outils,
 *  légende et frise) : on cherche la distance à laquelle ses points projetés y tiennent, puis on centre par décalage de vue. */
function Flight({ pts, level, id }: { pts: [number, number][]; level: string; id: string }) {
  const { camera, size, controls, invalidate } = useThree() as any;
  const to = useRef<{ p: THREE.Vector3; t: THREE.Vector3; o: [number, number] } | null>(null), first = useRef(true), off = useRef<[number, number]>([0, 0]);
  const apply = () => camera.setViewOffset(size.width, size.height, off.current[0], off.current[1], size.width, size.height);
  useEffect(() => {
    const W = size.width, H = size.height, phone = W < 560;
    const I = phone ? { l: 12, r: 12, t: 92, b: 176 } : { l: 168, r: 118, t: 84, b: 118 };
    const ew = Math.max(120, W - I.l - I.r), eh = Math.max(120, H - I.t - I.b);
    let a = 1e9, b = 1e9, c = -1e9, d = -1e9;
    for (const [x, y] of pts) { a = Math.min(a, x); b = Math.min(b, y); c = Math.max(c, x); d = Math.max(d, y); }
    const hi = level === "national" ? 0.64 : level === "gov" ? 0.5 : 0.3, tilt = level === "national" ? 0.6 : level === "site" ? 0.95 : 0.8;
    const tgt = new THREE.Vector3((a + c) / 2, 0.1, -(b + d) / 2), dir = new THREE.Vector3(level === "national" ? 0 : -0.12, Math.cos(tilt), Math.sin(tilt)).normalize();
    const cam = new THREE.PerspectiveCamera(camera.fov, W / H, 0.05, 80), v = new THREE.Vector3();
    const box = (dist: number) => {
      cam.position.copy(tgt).addScaledVector(dir, dist); cam.lookAt(tgt); cam.updateMatrixWorld();
      let l = 1e9, r = -1e9, u = 1e9, w = -1e9;
      for (const [x, y] of pts) for (const h of [0, hi]) { v.set(x, h, -y).project(cam); const sx = ((v.x + 1) / 2) * W, sy = ((1 - v.y) / 2) * H; l = Math.min(l, sx); r = Math.max(r, sx); u = Math.min(u, sy); w = Math.max(w, sy); }
      return [l, r, u, w];
    };
    let lo = 0.6, up = 60;
    for (let i = 0; i < 22; i++) { const m = (lo + up) / 2, q = box(m); if (q[1] - q[0] <= ew && q[3] - q[2] <= eh) up = m; else lo = m; }
    const q = box(up), o: [number, number] = [(q[0] + q[1]) / 2 - (I.l + ew / 2), (q[2] + q[3]) / 2 - (I.t + eh / 2)];
    const p = tgt.clone().addScaledVector(dir, up);
    to.current = { p, t: tgt, o };
    if (first.current || reduced()) {
      off.current = o; apply();
      const still = reduced() || intro.done || level !== "national";
      camera.position.copy(still ? p : p.clone().add(new THREE.Vector3(-up * 0.16, -up * 0.1, up * 0.12)));
      if (controls) { controls.target.copy(tgt); controls.update(); first.current = false; }
    }
    invalidate();
  }, [pts, level, id, controls, size.width, size.height]);
  useEffect(() => {
    if (!controls) return;
    const stop = () => { if (intro.done) to.current = null; };
    const skip = () => { if (!intro.done) { intro.skip = true; invalidate(); } };
    controls.addEventListener("start", stop); addEventListener("pointerdown", skip); addEventListener("keydown", skip); addEventListener("wheel", skip, { passive: true });
    return () => { controls.removeEventListener("start", stop); removeEventListener("pointerdown", skip); removeEventListener("keydown", skip); removeEventListener("wheel", skip); };
  }, [controls]);
  useFrame((_, dt) => {
    if (!to.current || !controls) return;
    const { p, t, o } = to.current, k = intro.skip && !intro.done ? 1 : 1 - Math.exp((intro.done ? -3.8 : -4.6) * Math.min(dt, 0.05));
    camera.position.lerp(p, k); controls.target.lerp(t, k);
    off.current = [off.current[0] + (o[0] - off.current[0]) * k, off.current[1] + (o[1] - off.current[1]) * k]; apply();
    controls.update();
    if (camera.position.distanceTo(p) < 0.004) { to.current = null; intro.done = true; } else invalidate();
  });
  return null;
}

/** Étiquettes HTML projetées depuis la scène ; celles qui se chevauchent cèdent la place à la zone la mieux classée. */
function Labels({ geo, labels, y, box }: { geo: Geo; labels: StageProps["labels"]; y: (id: string) => number; box: RefObject<HTMLDivElement | null> }) {
  const { camera, size } = useThree();
  useFrame(() => {
    const kept: [number, number, number, number][] = [];
    labels.forEach((l, i) => {
      const el = box.current?.children[i] as HTMLElement | undefined, f = geo.byId[l.id];
      if (!el || !f) return;
      V.set(f.c[0], y(l.id) + 0.04, -f.c[1]).project(camera);
      const x = ((V.x + 1) / 2) * size.width, y0 = ((1 - V.y) / 2) * size.height, w = el.offsetWidth, h = el.offsetHeight, m = size.width < 560 ? 8 : 4;
      let r: [number, number, number, number] = [0, 0, 0, 0], hide = true;
      for (const [dx, dy] of [[0, -h / 2 - 4], [w / 2 + 14, 0], [-w / 2 - 14, 0], [0, h / 2 + 12], [w / 2 + 14, -h - 2], [-w / 2 - 14, -h - 2]]) {
        r = [x + dx - w / 2, y0 + dy - h / 2, x + dx + w / 2, y0 + dy + h / 2];
        hide = V.z > 1 || r[0] < m || r[2] > size.width - m || r[1] < 60 || r[3] > size.height - 100 || kept.some((k) => r[0] < k[2] + 4 && r[2] > k[0] - 4 && r[1] < k[3] + 3 && r[3] > k[1] - 3);
        if (!hide) break;
      }
      if (!hide) kept.push(r);
      el.style.transform = `translate(${r[0].toFixed(1)}px, ${r[1].toFixed(1)}px)`;
      el.style.visibility = hide ? "hidden" : "visible";
    });
  });
  return null;
}

function Scene(p: StageProps & { box: RefObject<HTMLDivElement | null> }) {
  const { geo, zone, layer } = p;
  const top = (r: ZoneRow[]) => Math.max(...r.map((z) => z.v ?? 0), layer.stops[0] / 2);
  const maxG = useMemo(() => top(p.gov), [p.gov]), maxD = useMemo(() => top(p.deleg), [p.deleg]);
  const gmap = useMemo(() => new Map(p.gov.map((z) => [z.id, z])), [p.gov]), dmap = useMemo(() => new Map(p.deleg.map((z) => [z.id, z])), [p.deleg]);
  const site = zone.level === "site" ? p.sites.find((s) => s.id === zone.id) : undefined;
  const delegId = zone.level === "deleg" ? zone.id : zone.level === "site" ? site?.deleg ?? null : null;
  const govId = zone.level === "gov" ? zone.id : delegId ? delegId.split(".")[0] : site?.gov ?? null;
  const inval = useThree((s) => s.invalidate);
  useEffect(() => { inval(); });
  const hOf = (z: ZoneRow | undefined, amp: number) => (!z || z.v === null ? 0.12 : 0.14 + (amp * z.v) / (z.id.includes(".") ? maxD : maxG));
  const gb = govId ? geo.byId[govId]?.box : undefined;
  const dAmp = delegId ? 0.05 : gb ? Math.min(0.55, 0.13 * Math.max(gb[2] - gb[0], gb[3] - gb[1])) : 0.5;
  const dels = useMemo(() => (govId ? geo.deleg.filter((d) => d.gov === govId) : []), [geo, govId]);
  const box = useMemo<[number, number, number, number]>(() => {
    if (site?.lon !== undefined) { const x = px(site.lon!), y = py(site.lat!), r = 0.3; return [x - r, y - r, x + r, y + r]; }
    if (delegId && geo.byId[delegId]) { const b = geo.byId[delegId].box; return [b[0] - 0.1, b[1] - 0.1, b[2] + 0.1, b[3] + 0.1]; }
    return govId && geo.byId[govId] ? geo.byId[govId].box : [0, 0, 4, 7];
  }, [site?.id, delegId, govId, geo]);
  const pts = useMemo<[number, number][]>(() => {
    if (site?.lon !== undefined || delegId) return [[box[0], box[1]], [box[2], box[1]], [box[0], box[3]], [box[2], box[3]]];
    return (govId ? [geo.byId[govId]] : geo.gov).flatMap((f) => f.rings.flatMap((r) => r[0].filter((_, i) => i % 4 === 0)));
  }, [box, site?.id, delegId, govId, geo]);
  const hover = (f: Feat, row?: ZoneRow) => (e: any) => { e.stopPropagation(); p.onHover({ kind: "zone", id: f.id, x: e.clientX, y: e.clientY, row: row ?? { id: f.id, name: f.name, n: 0, hit: 0, v: null, mean: null, low: true } }); };
  const out = () => p.onHover(null);
  const heightAt = (id: string) => (id.includes(".") ? hOf(dmap.get(id), dAmp) : hOf(gmap.get(id), 1.5));
  const baseOf = (r: ZoneRow) => (delegId ? (r.deleg === delegId ? hOf(dmap.get(r.deleg!), dAmp) : 0.1) : govId ? hOf(dmap.get(r.deleg!), dAmp) : hOf(gmap.get(r.gov!), 1.5));
  const span = Math.max(box[2] - box[0], box[3] - box[1]);
  const rad = zone.level === "site" ? 0.02 : delegId ? Math.min(0.035, 0.012 + span * 0.008) : govId ? 0.022 : 0.026;
  return (
    <>
      <color attach="background" args={["#000000"]} />
      <hemisphereLight args={["#ffffff", "#8a7868", 1.35]} />
      <directionalLight position={[-7, 11, -4]} intensity={2.15} castShadow shadow-mapSize={[2048, 2048]} shadow-camera-left={-9} shadow-camera-right={9} shadow-camera-top={10} shadow-camera-bottom={-10} shadow-bias={-0.0006} shadow-normalBias={0.02} />
      <directionalLight position={[8, 3, 9]} intensity={0.55} color="#ffd2ac" />
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.04, 0]} receiveShadow onClick={(e) => { if (e.delta < 5 && zone.level !== "national") p.onPick({ level: "national", id: "tn" }); }}>
        <planeGeometry args={[60, 60]} /><meshStandardMaterial color="#060606" roughness={1} />
      </mesh>
      <Graticule />
      {geo.gov.map((f) => f.id === govId ? null : (
        <Block key={f.id} f={f} h={govId ? FLAT : hOf(gmap.get(f.id), 1.5)} color={colorOf(layer, gmap.get(f.id)?.v)} dim={!!govId} hot={p.hover === f.id} selected={false} delay={govId || intro.done ? 0 : 0.05 + (f.c[1] + 8) * 0.03}
          interactive onClick={() => p.onPick({ level: "gov", id: f.id })} onMove={hover(f, gmap.get(f.id))} onOut={out} />))}
      {dels.map((f) => {
        const dim = !!delegId && f.id !== delegId, z = dmap.get(f.id);
        return <Block key={f.id} f={f} h={dim ? 0.1 : hOf(z, dAmp)} color={z ? colorOf(layer, z.v) : NE} dim={dim} hot={p.hover === f.id} selected={f.id === delegId} delay={0.02} interactive onClick={() => p.onPick({ level: "deleg", id: f.id })} onMove={hover(f, z)} onOut={out} />;
      })}
      <Sites rows={p.sites} layer={layer} base={baseOf} radius={rad} tall={zone.level === "site" ? 0.16 : delegId ? Math.min(0.5, span * 0.3) : govId ? Math.min(0.6, span * 0.16) : 0.75} selected={site?.id ?? null} hot={p.hover} onPick={(id) => p.onPick({ level: "site", id })} onHover={p.onHover} />
      {site?.lon !== undefined && <Swarm rows={p.clients} at={[px(site.lon!), py(site.lat!)]} y={baseOf(site)} onClient={p.onClient} onHover={p.onHover} hot={p.hover} />}
      {site?.lon !== undefined ? <Pulse at={[px(site.lon!), baseOf(site) + 0.006, -py(site.lat!)]} r={0.12} /> : null}
      <Labels geo={geo} labels={p.labels} y={heightAt} box={p.box} />
      <MapControls makeDefault enableDamping dampingFactor={0.12} minDistance={0.5} maxDistance={60} maxPolarAngle={1.25} zoomToCursor />
      <Flight pts={pts} level={zone.level} id={zone.id} />
    </>
  );
}

export default function Stage(p: StageProps) {
  const [lost, setLost] = useState(false), box = useRef<HTMLDivElement>(null);
  if (lost) return <div className="stage-msg">Le contexte 3D a été interrompu. Passer en vue 2D ou recharger la page.</div>;
  return (<>
    <Canvas shadows="percentage" flat frameloop="demand" dpr={[1, 1.75]} camera={{ fov: 32, near: 0.05, far: 140, position: [0, 16, 8] }} gl={{ antialias: true, powerPreference: "high-performance" }} style={{ cursor: p.hover ? "pointer" : "grab" }}
      onCreated={({ gl }) => gl.domElement.addEventListener("webglcontextlost", () => setLost(true))} aria-hidden="true">
      <Scene {...p} box={box} />
    </Canvas>
    <div className="tags" ref={box} aria-hidden="true">{p.labels.map((l) => <div className="tag3d" key={l.id}><b>{l.text}</b><span>{l.sub}</span></div>)}</div>
  </>);
}
