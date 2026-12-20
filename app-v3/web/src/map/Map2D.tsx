import { useMemo } from "react";
import { colorOf } from "../fmt";
import type { HoverInfo, StageProps } from "../three/Stage";
import { path2d, px, py } from "./geo";

/** Vue 2D : repli sans WebGL, et vue accessible au clavier. Mêmes données, mêmes couleurs, mêmes clics. */
export default function Map2D({ geo, layer, zone, gov, deleg, sites, onPick, onHover, hover }: Omit<StageProps, "clients" | "onClient" | "labels">) {
  const site = zone.level === "site" ? sites.find((s) => s.id === zone.id) : undefined;
  const delegId = zone.level === "deleg" ? zone.id : site?.deleg ?? null;
  const govId = zone.level === "gov" ? zone.id : delegId ? delegId.split(".")[0] : site?.gov ?? null;
  const g = useMemo(() => new Map([...gov, ...deleg].map((z) => [z.id, z])), [gov, deleg]);
  const b = delegId ? geo.byId[delegId].box : govId ? geo.byId[govId].box : ([px(7.5), py(30.2), px(11.6), py(37.4)] as const);
  const m = Math.max(b[2] - b[0], b[3] - b[1]) * 0.08, w = b[2] - b[0] + 2 * m, h = b[3] - b[1] + 2 * m;
  const list = [...geo.gov.filter((f) => f.id !== govId), ...(govId ? geo.deleg.filter((d) => d.gov === govId) : [])];
  const ev = (kind: HoverInfo["kind"], id: string, row: any) => ({ onPointerMove: (e: any) => onHover({ kind, id, x: e.clientX, y: e.clientY, row }), onPointerLeave: () => onHover(null) });
  return (
    <svg className="map2d" viewBox={`${b[0] - m} ${-b[3] - m} ${w} ${h}`} role="group" aria-label="Carte de la Tunisie en deux dimensions">
      {list.map((f) => {
        const z = g.get(f.id), isG = !f.gov, off = !!govId && isG;
        const label = `${f.name} : ${z?.v == null ? "non évalué" : `${z.v} ${layer.unit}`}`;
        return <path key={f.id} d={path2d(f)} fill={off ? "#161616" : colorOf(layer, z?.v)} stroke={hover === f.id || f.id === delegId ? "#fff" : "#000"} strokeWidth={w * (hover === f.id || f.id === delegId ? 0.005 : 0.002)} tabIndex={0} role="button" aria-label={label}
          onClick={() => onPick({ level: isG ? "gov" : "deleg", id: f.id })} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick({ level: isG ? "gov" : "deleg", id: f.id }); } }}
          {...ev("zone", f.id, z ?? { id: f.id, name: f.name, v: null, n: 0, hit: 0, mean: null, low: true })} />;
      })}
      {sites.map((s) => <circle key={s.id} cx={px(s.lon!)} cy={-py(s.lat!)} r={w * (s.id === zone.id ? 0.016 : 0.009)} fill={colorOf(layer, s.v, true)} stroke={s.id === zone.id ? "#fff" : "#000"} strokeWidth={w * 0.002} onClick={() => onPick({ level: "site", id: s.id })} {...ev("site", s.id, s)} />)}
    </svg>
  );
}
