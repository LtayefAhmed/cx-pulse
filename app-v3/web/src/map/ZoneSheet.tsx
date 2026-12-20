import { ArrowDown, ArrowUp, Columns2, Download, Plus, Users } from "lucide-react";
import { useState } from "react";
import { url, useApi } from "../api";
import { cap, colorOf, dateFr, FAMILY, inkOn, MOIS, num, pct, pl, PRODUCT, qosPos, ramp, gravColor, signed, tok, unit } from "../fmt";
import { filterParams, useStore } from "../store";
import type { CustomerRow, LayerInfo, Level, MapData, ZoneRow } from "../types";
import { askAction, askExport, Failure, Seg, Skeleton, Hint } from "../ui/bits";
import { Bars, Line, Months } from "../ui/charts";

const WHAT: Record<Level, string> = { national: "Ensemble du territoire", gov: "Gouvernorat", deleg: "Délégation", site: "Site" };
export const zoneFilter = (level: Level, id: string) => (level === "national" ? {} : { [level]: id });

export default function ZoneSheet({ month, layer, rows, total, onHover, level, clients }: { month: number; layer: LayerInfo; rows: ZoneRow[]; total: MapData["total"]; onHover: (id: string | null) => void; level: Level; clients: CustomerRow[] }) {
  const { zone, filters, set, go, openClient } = useStore();
  const [tab, setTab] = useState<"reseau" | "churn" | "contacts">("reseau");
  const fp = filterParams(filters);
  const { data: z, error, stale, retry } = useApi<any>(url(`/api/zone/${zone.level}/${encodeURIComponent(zone.id)}`, { m: month, ...fp }));
  if (error) return <div className="sheet-in"><Failure msg={error} retry={retry} /></div>;
  if (!z) return <div className="sheet-in"><Skeleton lines={14} /></div>;
  const net = z.reseau, zf = { ...fp, ...zoneFilter(z.level, z.id) };
  const obs = z.churn.mois.find((r: any) => r.m === month);
  const part = z.part_sous, col = part === null ? "#e4e4e4" : colorOf(layerQoe, part);
  return (
    <div className="sheet-in" data-stale={stale || undefined}>
      <div className="sheet-h"><div><h1>{z.name}</h1><p>{WHAT[z.level as Level]}, {z.mois} 2026</p></div>
        <span className="badge" style={{ background: col, color: inkOn(col) }}>{part === null ? "QoE non évaluée" : `${num(part, 1)} % avec signal`}</span></div>
      <dl className="facts">
        <div><dt>Clients évalués</dt><dd>{num(z.evalues)}</dd></div>
        <div><dt>Avec signal</dt><dd>{num(z.sous)}</dd></div>
        <div><dt>Score QoE moyen</dt><dd>{num(z.qoe, 1)}</dd></div>
        {month === 11 || !obs ? <div><dt>Risque de churn</dt><dd>{pct(z.churn.risque, 1)}</dd></div> : <div><dt>Churn observé</dt><dd>{pct(obs.v, 1)}</dd></div>}
        <div><dt>Départs attendus</dt><dd>{num(z.churn.departs_attendus)}</dd></div>
        <div><dt>Score réseau</dt><dd>{net ? num(net.qos, 1) : "n.é."}{net?.delta != null && <small title={`par rapport à ${net.mois_prec}`} className={net.delta < 0 ? "down" : "up"}>{Math.abs(net.delta) < 0.05 ? "stable" : <>{net.delta < 0 ? <ArrowDown size={12} aria-hidden /> : <ArrowUp size={12} aria-hidden />}{signed(net.delta, 1)}</>}</small>}</dd></div>
      </dl>
      <Hint>{month !== 11 && <b>Score QoE et départs attendus : novembre 2026, seul mois noté. </b>}Signal d'alerte : score sous {z.niveaux.mobile} (mobile) ou {z.niveaux.maxbox} (Maxbox), le niveau d'un client en service sans problème repéré. {z.hors_service > 0 && `${pl(z.hors_service, "client")} hors service en octobre, ${z.hors_service > 1 ? "non évalués" : "non évalué"}.`} {z.couverture_smartcare !== null && `${num(z.couverture_smartcare)} % des clients évalués ont un relevé SmartCare.`}</Hint>
      <div className="row wrap acts">
        <button className="btn pri" onClick={() => askAction(z.actions[0] ? z.actions[0].label : "Analyser la zone", z.name, "zone", z.actions[0]?.n)}><Plus size={16} aria-hidden />Créer une action</button>
        <button className="btn" onClick={() => set({ screen: "clients", client: null })}><Users size={16} aria-hidden />Voir les clients</button>
        <button className="btn" onClick={() => askExport("clients", zf, `la population de ${z.name}`, z.evalues)}><Download size={16} aria-hidden />Exporter</button>
        {z.level !== "site" && <button className="btn" onClick={() => set({ compare: "" })}><Columns2 size={16} aria-hidden />Comparer</button>}
      </div>

      {z.level === "site" ? <SiteBlock z={z} clients={clients} openClient={openClient} onHover={onHover} /> : rows.length > 0 && (
        <section><h2>{level === "national" ? "Gouvernorats" : level === "gov" ? "Délégations" : "Sites"}, {layer.title.toLowerCase()}</h2>
          <Ranking rows={rows} layer={layer} site={level === "deleg"} onHover={onHover} go={(id) => go(level === "national" ? "gov" : level === "gov" ? "deleg" : "site", id)} />
          {total?.v != null && <Hint>{level === "national" ? "Moyenne nationale" : "Moyenne de la zone"} : {unit(total.v, layer.unit)}</Hint>}</section>)}

      {net && <section><h2>Pourquoi : cause réseau probable</h2>
        {z.level !== "site" && (net.causes.length ? <Bars rows={net.causes.slice(0, 4).map((c: any) => ({ key: c.id, label: c.label, v: c.n, text: pl(c.n, "site") }))} /> : <p className="empty small">Aucune dégradation notable sur les sites de la zone.</p>)}
        <div className="fams">{net.familles.map((f: any) => <div key={f.id} title={`Poids ${f.poids} % dans le score réseau`}><span>{f.label}</span><b style={{ background: f.note === null ? "#e4e4e4" : ramp(qosPos(f.note)), color: inkOn(f.note === null ? "#e4e4e4" : ramp(qosPos(f.note))) }}>{num(f.note, 1)}</b></div>)}</div>
        {z.kpis.length > 0 && <table className="tbl"><caption>KPI dégradés selon les seuils du dictionnaire</caption><thead><tr><th>KPI</th><th className="r">Valeur</th><th className="r">Seuil bon</th><th className="r">Note</th></tr></thead>
          <tbody>{z.kpis.slice(0, 5).map((k: any) => <tr key={k.tech + k.label}><td>{k.label}</td><td className="r">{num(k.value, 2)} {k.unit}</td><td className="r">{k.sens === ">" ? "≥" : "≤"} {num(k.bon, 1)}</td><td className="r"><b>{num(k.note, 1)}</b></td></tr>)}</tbody></table>}
        <Hint>{pl(net.incidents, "incident")} ce mois-ci, {pl(net.heures_panne, "heure")} de panne au total sur {pl(net.sites, "site")}. Association entre mesures, pas une preuve de causalité.</Hint></section>}

      <section><h2>Usages, par clients impactés</h2>
        <Bars rows={z.usages.map((u: any) => ({ key: u.id, label: u.label, v: u.impactes, text: u.score === null ? "n.é." : pl(u.impactes, "client"), title: u.score === null ? "Usage non observé" : `Score moyen ${num(u.score, 1)} sur ${num(u.n)} clients observés` }))} />
        <Hint>Impacté : score d'usage mesuré sous 65, SmartCare du 12/11 au 10/12. Un client peut compter dans plusieurs usages.</Hint></section>

      <section><div className="sec-h"><h2>Tendance</h2><Seg label="Indicateur" value={tab} onChange={setTab} options={[{ id: "reseau", label: "Réseau" }, { id: "churn", label: "Churn" }, { id: "contacts", label: "Contacts" }]} /></div>
        {tab === "reseau" && (net ? <Line label={`Score réseau mensuel, ${z.name}`} height={170} x={net.mois.map((r: any) => cap(MOIS[r.m]))} series={[{ name: "Score réseau", color: "#000", values: net.mois.map((r: any) => r.qos) }]} ticks={net.mois.map((r: any, i: number) => ({ i, label: MOIS[r.m] })).filter((_: any, i: number) => i % 2 === 0)} mark={{ v: 90, label: "seuil 90" }} /> : <p className="empty small">Les KPI radio commencent en février.</p>)}
        {tab === "churn" && <Line label={`Taux de churn observé, ${z.name}`} height={170} unit="%" x={[...z.churn.mois.map((r: any) => cap(MOIS[r.m])), "Nov. (prédit)"]} future={Math.max(0, z.churn.mois.length - 1)} series={[{ name: "Observé", color: "#000", values: [...z.churn.mois.map((r: any) => r.v), null] }, { name: "Prédit", color: "#d95f00", dash: true, values: [...z.churn.mois.map((r: any, i: number) => (i === z.churn.mois.length - 1 ? r.v : null)), z.churn.risque] }]} ticks={z.churn.mois.map((r: any, i: number) => ({ i, label: MOIS[r.m] })).filter((_: any, i: number) => i % 2 === 0)} domain={[0, Math.max(2, ...z.churn.mois.map((r: any) => r.v), z.churn.risque ?? 0) * 1.15]} />}
        {tab === "contacts" && <Months label="Contacts par mois et par famille" sel={Math.min(month, 11)} keys={[{ name: "Technique", color: "#000" }, { name: "Commerciale", color: "#d95f00" }, { name: "Résiliation", color: "#a5101f" }, { name: "Autre ou non renseignée", color: "#c9c9c9" }]} rows={z.contacts.map((c: any) => ({ m: c.m, label: MOIS[c.m], parts: [c.technique, c.commerciale, c.resiliation, c.autre + c.inconnu], tip: `${cap(MOIS[c.m])} : ${num(c.n)} contacts\n${num(c.taux, 1)} pour 1 000 clients\nTechnique ${num(c.technique)}\nCommerciale ${num(c.commerciale)}\nRésiliation ${num(c.resiliation)}` }))} />}
      </section>

      {z.motifs.length > 0 && <section><h2>Motifs de contact depuis janvier</h2><Bars rows={z.motifs.map((c: any) => ({ key: c.code, label: <>{c.label} <small>{FAMILY[c.family]}</small></>, v: c.n }))} />
        <Hint>{num(z.multi)} multi-réclamants (3 contacts ou plus du même type dans un mois), {num(z.reapparus)} motifs réapparus deux mois d'affilée. Motifs observés, complétés par la prédiction T2 quand le CRM est vide.</Hint></section>}

      {z.sites && z.sites.length > 0 && level !== "deleg" && <section><h2>Sites les plus dégradés</h2><table className="tbl"><thead><tr><th>Site</th><th className="r">Score</th><th className="r">Clients</th><th className="r">Récurrence</th></tr></thead>
        <tbody>{z.sites.map((s: any) => <tr key={s.id} className="click" onClick={() => go("site", s.id)} onPointerEnter={() => onHover(s.id)} onPointerLeave={() => onHover(null)}><td><button className="lnk" onClick={(e) => { e.stopPropagation(); go("site", s.id); }}>{s.id}</button></td><td className="r"><b className="pill" style={{ background: ramp(qosPos(s.qos)), color: inkOn(ramp(qosPos(s.qos))) }}>{num(s.qos, 1)}</b></td><td className="r">{num(s.clients)}</td><td className="r">{s.rec ?? 0} sem. / {s.rec_n ?? 0}</td></tr>)}</tbody></table>
        <Hint>Récurrence : semaines complètes sous 90 parmi les quatre dernières du mois.</Hint></section>}
      <p className="src">{z.source}</p>
    </div>
  );
}
const layerQoe = { id: "qoe", stops: [5, 10, 20] } as LayerInfo;

function Ranking({ rows, layer, site, onHover, go }: { rows: ZoneRow[]; layer: LayerInfo; site: boolean; onHover: (id: string | null) => void; go: (id: string) => void }) {
  const [all, setAll] = useState(false);
  const r = site && layer.id === "qos" ? rows.slice().sort((a, b) => (a.v ?? 999) - (b.v ?? 999)) : rows;
  const max = Math.max(...r.map((z) => z.v ?? 0), 0.01), show = all ? r : r.slice(0, 8);
  return <><ul className="rank">{show.map((z) => <li key={z.id}><button onClick={() => go(z.id)} onPointerEnter={() => onHover(z.id)} onPointerLeave={() => onHover(null)} onFocus={() => onHover(z.id)} onBlur={() => onHover(null)}><span>{z.name}</span><i><i style={{ width: z.v === null ? 0 : `${Math.max(1, (100 * z.v) / max)}%`, background: colorOf(layer, z.v, site) }} /></i><b>{unit(z.v, site && layer.id === "qos" ? "" : layer.unit)}</b></button></li>)}</ul>
    {r.length > 8 && <button className="lnk" onClick={() => setAll(!all)}>{all ? "Réduire la liste" : `Afficher les ${num(r.length)} zones`}</button>}</>;
}

function SiteBlock({ z, clients, openClient, onHover }: { z: any; clients: CustomerRow[]; openClient: (id: string) => void; onHover: (id: string | null) => void }) {
  const s = z.site;
  return <>
    <section className="cause"><h2>{s.cause_label ?? "Cause non évaluée"}</h2><p>{pl(s.recurrence ?? 0, "semaine")} sous 90 sur {s.recurrence_sur ?? 0}. {s.heures_chargees_degradees !== null && `${num(s.heures_chargees_degradees)} % des heures chargées de novembre étiquetées dégradées en 4G.`}{z.prevision && ` Risque de passer sous 90 la semaine du ${dateFr(z.prevision.semaine)} : ${num(100 * z.prevision.proba)} %.`}</p>
      <p>{Object.entries(s.cellules).filter(([, n]) => n).map(([t, n]) => `${n} cellules ${t}`).join(", ")}</p></section>
    <section><h2>Clients du site, par priorité</h2>{clients.length ? <table className="tbl"><thead><tr><th>Client</th><th>Ligne</th><th className="r">QoE</th><th className="r">Priorité</th></tr></thead><tbody>{clients.slice(0, 10).map((c) => <tr key={c.msisdn} className="click" onClick={() => openClient(c.msisdn)} onPointerEnter={() => onHover(c.msisdn)} onPointerLeave={() => onHover(null)}><td><button className="lnk" onClick={(e) => { e.stopPropagation(); openClient(c.msisdn); }} title={c.msisdn}>{tok(c.msisdn)}</button></td><td>{PRODUCT[c.product]}</td><td className="r"><i className="dot" style={{ background: gravColor(c.g_qoe) }} />{num(c.qoe, 1)}</td><td className="r"><b>{num(c.priority, 1)}</b></td></tr>)}</tbody></table> : <p className="empty small">Aucun client évalué n'est rattaché à ce site avec ces filtres.</p>}</section>
    {z.semaines.length > 1 && <section><h2>Score par semaine</h2><Line label="Score réseau hebdomadaire du site" height={150} x={z.semaines.map((w: any) => `Semaine du ${dateFr(w.w)}`)} series={[{ name: "Score", color: "#000", values: z.semaines.map((w: any) => w.qos) }]} ticks={z.semaines.map((w: any, i: number) => ({ i, label: dateFr(w.w) })).filter((_: any, i: number) => i % 5 === 0)} mark={{ v: 90, label: "seuil 90" }} /></section>}
    {z.incidents.length > 0 && <section><h2>Derniers incidents</h2><ul className="log">{z.incidents.map((i: any) => <li key={i.incident_id}><span>{dateFr(i.a)}</span><b>{i.sous_famille || i.famille}</b><span>{num(i.duree_h, 1)} h, {String(i.criticite ?? "").toLowerCase()}</span></li>)}</ul></section>}
  </>;
}
