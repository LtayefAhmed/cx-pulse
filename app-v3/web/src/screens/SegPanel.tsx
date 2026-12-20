import { CalendarRange, ChevronDown, SlidersHorizontal, X } from "lucide-react";
import { useState } from "react";
import { url, useApi } from "../api";
import { num } from "../fmt";
import { useStore, type Adv } from "../store";

interface Facets { n: number; segments: { id: string; def: string; n: number }[]; types: Record<string, number>; signaux: Record<string, number>; activation: { y: number; n: number }[]; contacts: { a: string; b: string } }

const SIG: [string, string][] = [["quiet", "Ligne silencieuse"], ["late", "Box en retard"], ["cnov", "Contact en novembre"], ["coct", "Contact en octobre"]];
const TYPES: Record<string, string> = { PREPAYE: "Prépayé", HYBRIDE: "Hybride", POSTPAYE: "Postpayé" };
const FAM: [string, string][] = [["", "Tous motifs"], ["technique", "Technique"], ["commerciale", "Commerciale"], ["resiliation", "Résiliation"]];
const MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
const ym = (s?: string) => (s ? `${MONTHS[Number(s.slice(5, 7)) - 1]} ${s.slice(0, 4)}` : "");
const dm = (s?: string) => (s ? new Date(s + "T00:00").toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" }) : "");
const list = (s?: string) => (s ? s.split(",").filter(Boolean) : []);
const toggle = (s: string | undefined, v: string) => { const l = list(s); return (l.includes(v) ? l.filter((x) => x !== v) : [...l, v]).join(","); };

/** Résumé lisible de chaque filtre actif, avec la clé à effacer. */
function chips(a: Adv): { k: (keyof Adv)[]; label: string }[] {
  const out: { k: (keyof Adv)[]; label: string }[] = [];
  if (a.segs) out.push({ k: ["segs"], label: list(a.segs).join(", ") });
  if (a.act_from || a.act_to) out.push({ k: ["act_from", "act_to"], label: `Activée ${a.act_from && a.act_to ? `de ${ym(a.act_from)} à ${ym(a.act_to)}` : a.act_from ? `depuis ${ym(a.act_from)}` : `avant ${ym(a.act_to)}`}` });
  if (a.ct_from || a.ct_to || a.ct_fam) out.push({ k: ["ct_from", "ct_to", "ct_fam"], label: `Contact${a.ct_fam ? " " + a.ct_fam : ""}${a.ct_from ? ` du ${dm(a.ct_from)}` : ""}${a.ct_to ? ` au ${dm(a.ct_to)}` : ""}` });
  for (const s of list(a.sig)) out.push({ k: ["sig"], label: SIG.find(([k]) => k === s)?.[1] ?? s });
  if (a.type) out.push({ k: ["type"], label: TYPES[a.type] ?? a.type });
  if (a.churn_min) out.push({ k: ["churn_min"], label: `Risque ≥ ${a.churn_min} %` });
  if (a.qoe_max) out.push({ k: ["qoe_max"], label: `QoE ≤ ${a.qoe_max}` });
  return out;
}

export default function SegPanel({ base, total }: { base: Record<string, any>; total: number | undefined }) {
  const { adv, setAdv, set } = useStore(), [open, setOpen] = useState(Object.keys(adv).length > 0);
  const { data: f } = useApi<Facets>(open ? url("/api/customers/facets", base) : null);
  const act = chips(adv);
  const years = f?.activation.filter((x) => x.y >= 2016) ?? [], ymax = Math.max(1, ...years.map((x) => x.n)), older = f?.activation.filter((x) => x.y < 2016).reduce((a, x) => a + x.n, 0) ?? 0;
  const yr = (y: number) => adv.act_from === `${y}-01` && adv.act_to === `${y}-12`;
  return (
    <section className="segp" data-open={open}>
      <div className="segp-h">
        <button className="btn" aria-expanded={open} aria-controls="segp-b" onClick={() => setOpen(!open)}><SlidersHorizontal size={16} aria-hidden />Segmentation détaillée{act.length > 0 && <b className="cnt">{act.length}</b>}<ChevronDown size={16} aria-hidden className="chev" /></button>
        <ul className="chips" aria-label="Filtres actifs">{act.map((c) => <li key={c.label}><span>{c.label}</span><button aria-label={`Retirer le filtre ${c.label}`} onClick={() => setAdv(Object.fromEntries(c.k.map((k) => [k, k === "sig" ? toggle(adv.sig, list(adv.sig).find((s) => SIG.find(([x]) => x === s)?.[1] === c.label) ?? "") : ""])))}><X size={13} /></button></li>)}
          {act.length > 0 && <li className="clear"><button className="lnk" onClick={() => set({ adv: {} })}>Tout effacer</button></li>}</ul>
        <p className="segp-n" aria-live="polite">{total === undefined ? "" : <><b>{num(total)}</b> clients</>}</p>
      </div>
      {open && <div className="segp-b" id="segp-b">
        <fieldset className="g-seg"><legend>Segment de comportement</legend>
          <div className="segs">{(f?.segments ?? []).map((s) => <button key={s.id} aria-pressed={list(adv.segs).includes(s.id)} onClick={() => setAdv({ segs: toggle(adv.segs, s.id) })}><b>{s.id}<span>{num(s.n)}</span></b><small>{s.def}</small></button>)}</div></fieldset>
        <fieldset><legend><CalendarRange size={15} aria-hidden />Date d'activation de la ligne</legend>
          <div className="years" role="group" aria-label="Lignes activées par année">{older > 0 && <button aria-pressed={adv.act_to === "2015-12" && !adv.act_from} onClick={() => setAdv({ act_from: "", act_to: "2015-12" })} title={`${num(older)} lignes activées avant 2016`}><i style={{ height: `${(100 * Math.min(older, ymax)) / ymax}%` }} /><span>av.</span></button>}
            {years.map((x) => <button key={x.y} aria-pressed={yr(x.y)} onClick={() => setAdv(yr(x.y) ? { act_from: "", act_to: "" } : { act_from: `${x.y}-01`, act_to: `${x.y}-12` })} title={`${num(x.n)} lignes activées en ${x.y}`}><i style={{ height: `${(100 * x.n) / ymax}%` }} /><span>{String(x.y).slice(2)}</span></button>)}</div>
          <div className="dates"><label>Du<input type="month" value={adv.act_from ?? ""} max="2026-10" onChange={(e) => setAdv({ act_from: e.target.value })} /></label><label>au<input type="month" value={adv.act_to ?? ""} max="2026-10" onChange={(e) => setAdv({ act_to: e.target.value })} /></label></div></fieldset>
        <fieldset><legend><CalendarRange size={15} aria-hidden />Contact avec le service client</legend>
          <div className="presets">{[["Octobre", "2026-10-01", "2026-10-31"], ["Novembre", "2026-11-01", "2026-11-30"], ["Depuis septembre", "2026-09-01", ""]].map(([l, a, b]) => <button key={l} aria-pressed={adv.ct_from === a && (adv.ct_to ?? "") === b} onClick={() => setAdv({ ct_from: a, ct_to: b })}>{l}</button>)}</div>
          <div className="dates"><label>Du<input type="date" value={adv.ct_from ?? ""} min={f?.contacts.a} max={f?.contacts.b} onChange={(e) => setAdv({ ct_from: e.target.value })} /></label><label>au<input type="date" value={adv.ct_to ?? ""} min={f?.contacts.a} max={f?.contacts.b} onChange={(e) => setAdv({ ct_to: e.target.value })} /></label>
            <label>Motif<select value={adv.ct_fam ?? ""} onChange={(e) => setAdv({ ct_fam: e.target.value })}>{FAM.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label></div></fieldset>
        <fieldset><legend>Signaux et offre</legend>
          <div className="presets">{SIG.map(([k, l]) => <button key={k} aria-pressed={list(adv.sig).includes(k)} onClick={() => setAdv({ sig: toggle(adv.sig, k) })}>{l}{f && <span>{num(f.signaux[k])}</span>}</button>)}</div>
          <div className="presets">{Object.entries(f?.types ?? {}).map(([k, n]) => <button key={k} aria-pressed={adv.type === k} onClick={() => setAdv({ type: adv.type === k ? "" : k })}>{TYPES[k] ?? k}<span>{num(n)}</span></button>)}</div></fieldset>
        <fieldset><legend>Seuils</legend>
          <label className="rng2"><span>Risque de départ au moins <b>{adv.churn_min ?? 0} %</b></span><input type="range" min={0} max={90} step={5} value={adv.churn_min ?? 0} onChange={(e) => setAdv({ churn_min: e.target.value === "0" ? "" : e.target.value })} /></label>
          <label className="rng2"><span>Score QoE au plus <b>{adv.qoe_max ?? 100}</b></span><input type="range" min={0} max={100} step={5} value={adv.qoe_max ?? 100} onChange={(e) => setAdv({ qoe_max: e.target.value === "100" ? "" : e.target.value })} /></label></fieldset>
      </div>}
    </section>);
}
