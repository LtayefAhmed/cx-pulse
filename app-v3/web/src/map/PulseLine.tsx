import { useMemo } from "react";
import { useApi } from "../api";
import { MOIS, num } from "../fmt";
import { useStore } from "../store";
import type { LayerInfo } from "../types";
import { useWidth } from "../ui/charts";

/** Sélecteur de période : le pouls du réseau, jour par jour. Chaque mois est un bouton ; la courbe est le score réseau national réel. */
export default function PulseLine({ layer, months }: { layer: LayerInfo; months: string[] }) {
  const { m, set } = useStore();
  const { data } = useApi<{ tendance: { d: string; qos: number }[] }>("/api/executive");
  const [ref, w] = useWidth<HTMLDivElement>();
  const H = 46;
  const p = useMemo(() => {
    if (!data?.tendance.length || !w) return null;
    const v = data.tendance.map((t) => t.qos), lo = Math.min(...v), hi = Math.max(...v);
    const X = (d: string) => { const [, mm, dd] = d.split("-").map(Number); return ((mm - 1 + (dd - 1) / new Date(2026, mm, 0).getDate()) / 12) * w; };
    return { d: data.tendance.map((t, i) => `${i ? "L" : "M"}${X(t.d).toFixed(1)},${(4 + (H - 8) * (1 - (t.qos - lo) / (hi - lo || 1))).toFixed(1)}`).join(""), lo, hi };
  }, [data, w]);
  const on = layer.periods.includes(m);
  return (
    <div className="pulse" aria-label="Période">
      <div className="pulse-g" ref={ref}>
        {p && <svg width={w} height={H} aria-hidden><path d={p.d} className="p0" /><clipPath id="pm"><rect x={((m - 1) / 12) * w} width={w / 12} height={H} /></clipPath><path d={p.d} className="p1" clipPath="url(#pm)" /></svg>}
        <div className="pulse-m" role="group" aria-label="Mois de 2026">{MOIS.slice(1).map((t, i) => { const k = i + 1, ok = layer.periods.includes(k); return <button key={k} aria-pressed={on && m === k} data-off={!ok} aria-label={`${months[k]} 2026${ok ? "" : ", pas de mesure pour cette couche"}`} title={ok ? `${months[k]} 2026` : `${layer.label} : pas de mesure en ${months[k]}`} onClick={() => ok ? set({ m: k }) : set({ toast: `${layer.label} : pas de mesure en ${months[k]} 2026` })}><span>{t}</span></button>; })}</div>
      </div>
      {p && <p>Score réseau national par jour, de {num(p.lo, 1)} à {num(p.hi, 1)} sur 100</p>}
    </div>
  );
}
