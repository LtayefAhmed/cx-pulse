import { Download, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { post, url, useApi } from "../api";
import { useGeo } from "../map/geo";
import { zoneFilter } from "../map/ZoneSheet";
import { inkOn, num, pct, pl, PRODUCT, qosPos, ramp, VALUE } from "../fmt";
import { filterParams, useStore } from "../store";
import type { CustomerRow } from "../types";
import { askAction, askExport, Empty, Failure, Seg, Skeleton, Hint } from "../ui/bits";
import { ClientTable, Pager } from "./Clients";

export default function Priorities() {
  const { prio, set, filters, zone, openClient, go, meta } = useStore(), geo = useGeo();
  const [page, setPage] = useState(1), [sel, setSel] = useState<string[]>([]);
  const fp = { ...filterParams(filters), ...(prio === "clients" || zone.level !== "site" ? zoneFilter(zone.level, zone.id) : {}) };
  useEffect(() => { setPage(1); setSel([]); }, [prio, JSON.stringify(fp)]);
  const { data, error, retry, stale } = useApi<any>(url(`/api/priorities/${prio}`, { ...fp, page, size: prio === "sites" ? 40 : 25 }));
  const T = { clients: ["Qui appeler en premier", "Clients en service, classés par gravité de l'expérience, risque de churn et valeur."], sites: ["Quels sites réparer en premier", "Sites classés par clients rattachés, points de qualité perdus et récurrence."], segments: ["Quel segment cibler", "Groupes de clients classés par départs attendus en novembre et par valeur."] }[prio];
  const zn = zone.level === "national" ? "Tunisie entière" : geo?.byId[zone.id]?.name ?? zone.id;
  const rows = data?.rows as any[] | undefined, ready = rows && (prio === "clients" ? "total" in data : !("total" in data) && (!rows.length || (prio === "segments") === ("value_band" in rows[0])));
  return (
    <main className="page">
      <div className="page-h"><div><h1>{T[0]}</h1><p>{T[1]} Périmètre : {zn}.{zone.level !== "national" && <> <button className="lnk" onClick={() => set({ zone: { level: "national", id: "tn" } })}>Voir tout le pays</button></>}</p></div>
        <div className="row wrap"><Seg label="Type de priorité" value={prio} onChange={(p) => set({ prio: p })} options={[{ id: "clients", label: "Clients" }, { id: "sites", label: "Sites" }, { id: "segments", label: "Segments" }]} />
          <button className="btn" onClick={() => askExport(prio, fp, `la liste ${prio === "clients" ? "des clients" : prio === "sites" ? "des sites" : "des segments"} prioritaires`, prio === "clients" ? data?.total : undefined)}><Download size={16} aria-hidden />Exporter</button></div></div>
      {data && <div className="rule"><b>{data.rule}</b><p>{data.rule_text}</p></div>}
      {error ? <Failure msg={error} retry={retry} /> : !ready ? <Skeleton lines={12} h={30} /> : rows!.length === 0 ? <Empty>Rien à classer avec ces filtres.</Empty> : <div data-stale={stale || undefined}>
        {prio === "clients" && <><ClientTable rows={rows as CustomerRow[]} onOpen={openClient} /><Pager page={page} size={25} total={data.total} set={setPage} /></>}
        {prio === "sites" && <><Simulator sel={sel} clear={() => setSel([])} familles={meta!.familles} />
          <div className="scroll-x"><table className="tbl big"><thead><tr><th><span className="sr">Choisir</span></th><th>Site</th><th>Délégation</th><th className="r">P</th><th className="r">Clients</th><th className="r">Départs attendus</th><th className="r">Score réseau</th><th className="r">Récurrence</th><th>Cause probable</th><th>Action proposée</th><th /></tr></thead>
            <tbody>{rows!.map((s) => <tr key={s.id}><td><input type="checkbox" aria-label={`Choisir le site ${s.id} pour la simulation`} checked={sel.includes(s.id)} onChange={(e) => setSel(e.target.checked ? [...sel, s.id] : sel.filter((x) => x !== s.id))} /></td><td><button className="lnk" onClick={() => go("site", s.id)}>{s.id}</button></td><td>{s.deleg_name ?? s.gov_name ?? "Inconnue"}</td><td className="r"><b>{num(s.p, 1)}</b></td><td className="r">{num(s.clients)}</td><td className="r">{num(s.departs, 1)}</td><td className="r"><b className="pill" style={{ background: ramp(qosPos(s.qos)), color: inkOn(ramp(qosPos(s.qos))) }}>{num(s.qos, 1)}</b></td><td className="r">{s.rec ?? 0} sem. / {s.rec_n ?? 0}</td><td>{s.cause_label}</td><td>{s.action_label}</td><td><button className="icon" aria-label={`Créer une action pour ${s.id}`} onClick={() => askAction(s.action_label, s.id, "site", s.clients)}><Plus size={16} /></button></td></tr>)}</tbody></table></div></>}
        {prio === "segments" && <div className="scroll-x"><table className="tbl big"><thead><tr><th>Segment</th><th>Ligne</th><th>Valeur</th><th className="r">Clients</th><th className="r">Risque moyen</th><th className="r">Départs attendus</th><th className="r">Avec signal</th><th className="r">Contacts, 3 mois</th><th>Action proposée</th><th /></tr></thead>
          <tbody>{rows!.map((s) => <tr key={s.product + s.segment + s.value_band}><td><b>{s.segment}</b></td><td>{PRODUCT[s.product]}</td><td>{VALUE[s.value_band]}</td><td className="r">{num(s.n)}</td><td className="r">{pct(s.risque, 1)}</td><td className="r"><b>{num(s.departs, 0)}</b></td><td className="r">{pct(s.part_sous, 1)}</td><td className="r">{num(s.contacts, 2)}</td><td>{s.action_label}</td><td><button className="btn" onClick={() => set({ filters: { product: s.product, segment: s.segment, value: s.value_band, offer: "" }, prio: "clients" })}>Voir les clients</button></td></tr>)}</tbody></table></div>}
      </div>}
    </main>);
}

function Simulator({ sel, clear, familles }: { sel: string[]; clear: () => void; familles: { id: string; label: string }[] }) {
  const [fam, setFam] = useState("debit"), [gain, setGain] = useState(50), [r, setR] = useState<any>(null), [err, setErr] = useState("");
  useEffect(() => { setR(null); if (!sel.length) return; const h = setTimeout(() => post("/api/simulate", { sites: sel, famille: fam, gain }).then((x) => { setR(x); setErr(""); }, (e) => setErr(e.message)), 200); return () => clearTimeout(h); }, [sel, fam, gain]);
  return (
    <section className="sim"><div><h2>Simuler une action curative</h2><p>{sel.length ? `${pl(sel.length, "site choisi", "sites choisis")}. ` : "Cocher des sites dans le tableau pour estimer l'effet sur leur score réseau."}{sel.length > 0 && <button className="lnk" onClick={clear}>Tout décocher</button>}</p></div>
      {sel.length > 0 && <><label className="sel"><span>Famille de KPI traitée</span><select value={fam} onChange={(e) => setFam(e.target.value)}>{familles.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}</select></label>
        <label className="rng"><span>Points récupérés : {gain} %</span><input type="range" min={10} max={100} step={10} value={gain} onChange={(e) => setGain(Number(e.target.value))} /></label>
        {err ? <p className="err">{err}</p> : r && <div className="sim-r"><p><b>{pl(r.sites_repasses, "site repasse", "sites repassent")}</b> au-dessus de 90, soit <b>{pl(r.clients_concernes, "client")}</b>. Gain moyen : <b>{num(r.rows.reduce((a: number, x: any) => a + x.gain, 0) / Math.max(1, r.rows.length), 2)}</b> point.</p><Hint>{r.hypothese}</Hint></div>}</>}
    </section>);
}
