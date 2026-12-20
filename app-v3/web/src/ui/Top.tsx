import { BookOpen, Gauge, Map as MapIcon, MessageSquareText, Network, Search, SlidersHorizontal, Telescope, UserRound, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { get } from "../api";
import { PRODUCT, tok, VALUE } from "../fmt";
import { NO_FILTERS, useStore } from "../store";
import type { Screen } from "../types";

const TABS: { label: string; icon: any; screens: [Screen, string][] }[] = [
  { label: "Carte", icon: MapIcon, screens: [["carte", "Carte"], ["carte3d", "Carte 3D"]] }, { label: "Pilotage", icon: Gauge, screens: [["apercus", "Aperçus"], ["executif", "Vue exécutive"]] },
  { label: "Analyse", icon: Telescope, screens: [["risque", "Risque"], ["diagnostic", "Diagnostic"], ["segments", "Segments"]] }, { label: "Clients", icon: UserRound, screens: [["clients", "Clients"], ["priorites", "Priorités"]] },
  { label: "Agents", icon: Network, screens: [["agents", "Salle des agents"]] }, { label: "Méthode", icon: BookOpen, screens: [["methode", "Méthode"], ["modele", "Fiche modèle"]] },
];
/** Écrans du même groupe, à gauche des filtres. */
export function SubNav() {
  const { screen, set } = useStore(), g = TABS.find((x) => x.screens.some(([s]) => s === screen))!;
  if (g.screens.length < 2) return null;
  return <nav className="sub" aria-label={`Écrans ${g.label}`}>{g.screens.map(([s, l]) => <button key={s} aria-current={s === screen ? "page" : undefined} onClick={() => set({ screen: s, ...(s === "clients" ? { client: null } : {}) })}>{l}</button>)}</nav>;
}
interface Hit { type: string; id: string; name: string; sub: string }

function SearchBox() {
  const [t, setT] = useState(""), [hits, setHits] = useState<Hit[] | null>(null), [open, setOpen] = useState(false), [k, setK] = useState(0), [err, setErr] = useState("");
  const { go, openClient } = useStore();
  const ref = useRef<HTMLDivElement>(null), inp = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (t.trim().length < 2) { setHits(null); return; }
    const h = setTimeout(() => get<Hit[]>("/api/search?q=" + encodeURIComponent(t)).then((r) => { setHits(r); setK(0); setErr(""); }, (e) => setErr(e.message)), 160);
    return () => clearTimeout(h);
  }, [t]);
  useEffect(() => {
    const f = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const s = (e: KeyboardEvent) => { if (e.key === "/" && !/input|textarea|select/i.test((e.target as HTMLElement).tagName)) { e.preventDefault(); inp.current?.focus(); } };
    addEventListener("pointerdown", f); addEventListener("keydown", s); return () => { removeEventListener("pointerdown", f); removeEventListener("keydown", s); };
  }, []);
  const pick = (h: Hit) => { setOpen(false); setT(""); h.type === "client" ? openClient(h.id) : go(h.type as any, h.id); };
  return (
    <div className="search" ref={ref}>
      <Search size={17} aria-hidden />
      <input ref={inp} type="search" placeholder="Gouvernorat, délégation, site ou jeton client" aria-label="Rechercher un gouvernorat, une délégation, un site ou un client" role="combobox" aria-expanded={open && !!hits} aria-controls="hits" value={t} onFocus={() => setOpen(true)} onChange={(e) => { setT(e.target.value); setOpen(true); }}
        onKeyDown={(e) => { if (e.key === "Escape") { setOpen(false); inp.current?.blur(); } if (!hits?.length) return; if (e.key === "ArrowDown") { e.preventDefault(); setK((k + 1) % hits.length); } if (e.key === "ArrowUp") { e.preventDefault(); setK((k - 1 + hits.length) % hits.length); } if (e.key === "Enter") pick(hits[k]); }} />
      {open && (hits || err) && <ul id="hits" role="listbox">{err && <li className="none">{err}</li>}{hits?.length === 0 && <li className="none">Aucun résultat pour « {t} »</li>}{hits?.map((h, i) => <li key={h.type + h.id} role="option" aria-selected={i === k}><button tabIndex={-1} onPointerEnter={() => setK(i)} onClick={() => pick(h)}><b>{tok(h.name)}</b><span>{h.sub}</span></button></li>)}</ul>}
    </div>
  );
}

export function Top() {
  const { screen, set, agent, meta } = useStore();
  return (
    <header className="top">
      <a className="mark" href="#/carte" onClick={(e) => { e.preventDefault(); set({ screen: "carte", zone: { level: "national", id: "tn" } }); }} aria-label="CX PULSE, retour à la carte nationale"><svg viewBox="0 0 34 20" aria-hidden><path d="M0 12h8l3.5-9 6 16L21 9h13" /></svg><span>CX PULSE</span></a>
      <nav aria-label="Écrans">{TABS.map((t) => <button key={t.label} aria-current={t.screens.some(([s]) => s === screen) ? "page" : undefined} onClick={() => set({ screen: t.screens[0][0], ...(t.label === "Clients" ? { client: null } : {}) })}><t.icon size={19} aria-hidden /><span>{t.label}</span></button>)}</nav>
      <SearchBox />
      {meta?.mode === "fictif" && <strong className="fict">Données fictives</strong>}
      {screen !== "agents" && <button className="agent-b" aria-expanded={agent} aria-controls="agent" onClick={() => set({ agent: !agent })}><MessageSquareText size={18} aria-hidden /><span>Assistant</span></button>}
    </header>
  );
}

export function FilterBar() {
  const { meta, filters: f, setFilter, set, screen } = useStore();
  const [open, setOpen] = useState(false);
  if (!meta || ["methode", "modele", "apercus", "agents", "carte3d"].includes(screen)) return null;
  const n = Object.values(f).filter(Boolean).length;
  const off = meta.offers.filter((o) => !f.product || o.product === f.product);
  const S = (k: "product" | "offer" | "segment" | "value", label: string, all: string, opts: [string, string][]) => (
    <label className={"sel" + (f[k] ? " on" : "")}><span>{label}</span><select value={f[k]} onChange={(e) => setFilter({ [k]: e.target.value, ...(k === "product" ? { offer: "" } : {}) })}><option value="">{all}</option>{opts.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label>);
  return (
    <div className="filters" data-open={open}>
      <button className="btn only-sm" aria-expanded={open} onClick={() => setOpen(!open)}><SlidersHorizontal size={16} aria-hidden />Filtres{n > 0 && <b className="cnt">{n}</b>}</button>
      <div className="filters-in">
        {S("product", "Ligne de produit", "Toutes", [["mobile", PRODUCT.mobile], ["maxbox", PRODUCT.maxbox]])}
        {S("segment", "Segment", "Tous", meta.segments.map((s) => [s, s]))}
        {S("value", "Valeur", "Toutes", meta.values.map((v) => [v, VALUE[v]]))}
        {S("offer", "Offre", "Toutes", off.map((o) => [o.offer, o.offer]))}
        {n > 0 && <button className="btn ghost" onClick={() => set({ filters: NO_FILTERS })}><X size={15} aria-hidden />Effacer les filtres</button>}
      </div>
    </div>
  );
}
