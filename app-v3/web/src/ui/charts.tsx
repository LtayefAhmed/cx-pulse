import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { num } from "../fmt";

export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null), [w, set] = useState(0);
  useLayoutEffect(() => { const o = new ResizeObserver(([e]) => set(e.contentRect.width)); if (ref.current) o.observe(ref.current); return () => o.disconnect(); }, []);
  return [ref, w] as const;
}
export interface Serie { name: string; color: string; dash?: boolean; values: (number | null)[] }
export interface Band { from: number; to: number; label: string }

/** Courbe : une seule échelle verticale, réticule et valeurs au survol ou au clavier. */
export function Line({ x, series, height = 190, unit = "", digits = 1, bands = [], mark: refLine, ticks, label, domain, future, cells, margin }: {
  x: string[]; series: Serie[]; height?: number; unit?: string; digits?: number; bands?: Band[]; mark?: { v: number; label: string }; ticks: { i: number; label: string }[]; label: string; domain?: [number, number]; future?: number; cells?: number; margin?: { i: number; v: number; e: number }[];
}) {
  const [box, w] = useWidth<HTMLDivElement>(), [i, setI] = useState<number | null>(null), id = useId();
  const all = series.flatMap((s) => s.values).filter((v): v is number => v !== null);
  let lo = domain?.[0] ?? Math.min(...all, refLine?.v ?? Infinity), hi = domain?.[1] ?? Math.max(...all, refLine?.v ?? -Infinity);
  if (!domain) { const p = (hi - lo || 1) * 0.12; lo = Math.max(0, lo - p); hi += p; }
  const L = cells ?? 40, R = cells ? 0 : 12, T = bands.length ? 26 : 10, B = 24, n = x.length;
  const X = (k: number) => cells ? L + ((w - L) * (k + 0.5)) / n : L + ((w - L - R) * k) / Math.max(1, n - 1), Y = (v: number) => T + (height - T - B) * (1 - (v - lo) / (hi - lo || 1));
  const path = (v: (number | null)[]) => { let d = "", pen = false; v.forEach((y, k) => { if (y === null) { pen = false; return; } d += `${pen ? "L" : "M"}${X(k).toFixed(1)},${Y(y).toFixed(1)}`; pen = true; }); return d; };
  const step = niceStep((hi - lo) / 3), g: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) g.push(v);
  const move = (cx: number, el: Element) => { const r = el.getBoundingClientRect(); setI(Math.max(0, Math.min(n - 1, cells ? Math.floor(((cx - r.left - L) / (w - L)) * n) : Math.round(((cx - r.left - L) / (w - L - R)) * (n - 1))))); };
  return (
    <div className="chart" ref={box} style={{ height }}>
      {w > 0 && all.length > 0 && (
        <svg width={w} height={height} role="img" aria-label={label} tabIndex={0} aria-describedby={id} onPointerMove={(e) => move(e.clientX, e.currentTarget)} onPointerLeave={() => setI(null)} onBlur={() => setI(null)}
          onKeyDown={(e) => { if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); setI((k) => Math.max(0, Math.min(n - 1, (k ?? (e.key === "ArrowRight" ? -1 : n)) + (e.key === "ArrowRight" ? 1 : -1)))); } }}>
          {bands.map((b) => <g key={b.label}><rect x={X(b.from)} width={Math.max(2, X(b.to) - X(b.from))} y={T - 6} height={height - T - B + 6} fill="#000" opacity={0.055} /><text x={b.to - b.from < 2 ? X(b.from) + 2 : X((b.from + b.to) / 2)} y={12} textAnchor={b.to - b.from < 2 ? "end" : "middle"} className="t-axis strong">{b.label}</text></g>)}
          {g.map((v) => <g key={v}><line x1={L} x2={w - R} y1={Y(v)} y2={Y(v)} stroke="#e2e2e2" /><text x={L - 7} y={Y(v) + 4} textAnchor="end" className="t-axis">{num(v, step < 1 ? 1 : 0)}</text></g>)}
          {ticks.map((t) => <text key={t.i} x={X(t.i)} y={height - 6} textAnchor="middle" className="t-axis">{t.label}</text>)}
          {refLine && <g><line x1={L} x2={w - R} y1={Y(refLine.v)} y2={Y(refLine.v)} stroke="#a5101f" strokeDasharray="5 4" /><text x={w - R} y={Y(refLine.v) - 5} textAnchor="end" className="t-axis" fill="#a5101f">{refLine.label}</text></g>}
          {future !== undefined && <line x1={X(future)} x2={X(future)} y1={T - 6} y2={height - B} stroke="#000" strokeDasharray="2 3" />}
          {margin && margin.length > 1 && <path d={"M" + margin.map((b) => `${X(b.i).toFixed(1)},${Y(Math.min(hi, b.v + b.e)).toFixed(1)}`).join("L") + "L" + margin.slice().reverse().map((b) => `${X(b.i).toFixed(1)},${Y(Math.max(lo, b.v - b.e)).toFixed(1)}`).join("L") + "Z"} fill="#d95f00" opacity={0.2} />}
          {series.map((s) => <path key={s.name} d={path(s.values)} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeDasharray={s.dash ? "5 4" : undefined} />)}
          {i !== null && <g><line x1={X(i)} x2={X(i)} y1={T - 6} y2={height - B} stroke="#000" opacity={0.35} />{series.map((s) => s.values[i] !== null && <circle key={s.name} cx={X(i)} cy={Y(s.values[i]!)} r={4.5} fill={s.color} stroke="#fff" strokeWidth={2} />)}</g>}
        </svg>)}
      {all.length === 0 && <p className="empty small">Pas de mesure sur cette période.</p>}
      {i !== null && <div className="tip" style={{ left: Math.min(w - 150, Math.max(0, X(i) + 10)), top: T }}><b>{x[i]}</b>{series.map((s) => s.values[i] !== null && <span key={s.name}><i style={{ background: s.color }} />{s.name} : {num(s.values[i], digits)} {unit}</span>)}</div>}
      <p id={id} className="sr">{label}. Dernière valeur : {num(series[0]?.values.filter((v) => v !== null).at(-1) ?? null, digits)} {unit}.</p>
      {series.length > 1 && <div className="legend">{series.map((s) => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}</div>}
    </div>
  );
}
function niceStep(r: number) { const p = 10 ** Math.floor(Math.log10(r || 1)), m = r / p; return (m < 1.5 ? 1 : m < 3.5 ? 2 : m < 7.5 ? 5 : 10) * p; }

export function Bars({ rows, max, fmt }: { rows: { key: string; label: ReactNode; v: number; text?: string; color?: string; title?: string }[]; max?: number; fmt?: (v: number) => string }) {
  const m = max ?? Math.max(...rows.map((r) => r.v), 1);
  return <ul className="bars">{rows.map((r) => <li key={r.key} title={r.title}><span className="bars-l">{r.label}</span><span className="bars-t"><i style={{ width: `${Math.max(0.6, (100 * r.v) / m)}%`, background: r.color || "#000" }} /></span><span className="bars-v">{r.text ?? (fmt ? fmt(r.v) : num(r.v))}</span></li>)}</ul>;
}

/** Barres mensuelles empilées ou simples. */
export function Months({ rows, keys, height = 130, label, sel }: { rows: { m: number; label: string; parts: number[]; tip: string }[]; keys: { name: string; color: string }[]; height?: number; label: string; sel?: number }) {
  const [h, setH] = useState<number | null>(null);
  const max = Math.max(...rows.map((r) => r.parts.reduce((a, b) => a + b, 0)), 1);
  return (
    <div className="months" role="img" aria-label={label}>
      <div className="months-p" style={{ height }}>{rows.map((r, i) => (
        <div key={r.m} className={"month" + (sel === r.m ? " on" : "")} onPointerEnter={() => setH(i)} onPointerLeave={() => setH(null)}>
          <div className="month-b">{r.parts.map((p, k) => p > 0 && <i key={k} style={{ height: `${(100 * p) / max}%`, background: keys[k].color }} />)}</div><span>{r.label}</span>
        </div>))}</div>
      {h !== null && <div className="tip" style={{ left: `min(${(100 * h) / rows.length}%, calc(100% - 170px))`, top: -8 }}>{rows[h].tip.split("\n").map((t, i) => i ? <span key={i}>{t}</span> : <b key={i}>{t}</b>)}</div>}
      {keys.length > 1 && <div className="legend">{keys.map((k) => <span key={k.name}><i style={{ background: k.color }} />{k.name}</span>)}</div>}
    </div>
  );
}
