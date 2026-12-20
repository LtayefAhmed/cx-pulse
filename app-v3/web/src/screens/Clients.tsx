import { ArrowLeft, Download, MapPin, Phone, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { url, useApi } from "../api";
import { useGeo } from "../map/geo";
import { zoneFilter } from "../map/ZoneSheet";
import { cap, dateFr, FAMILY, inkOn, MOIS, num, pct, pl, PRODUCT, gravColor, tok, VALUE } from "../fmt";
import { filterParams, useStore } from "../store";
import type { CustomerRow } from "../types";
import { askAction, askExport, Empty, Failure, Seg, Skeleton, Hint } from "../ui/bits";
import { Line } from "../ui/charts";
import SegPanel from "./SegPanel";

const SHORT: Record<string, string> = { retention: "Fidélisation", box: "Diagnostic box", reactivation: "Réactivation", rappel_technique: "Rappel technique", rappel_commercial: "Rappel commercial", site: "Traiter le site", forfait: "Forfait anti-SOS", fidelisation: "Campagne", surveiller: "Surveiller" };

export function ClientTable({ rows, onOpen, cols = "full" }: { rows: CustomerRow[]; onOpen: (id: string) => void; cols?: "full" | "t1" }) {
  return (
    <div className="scroll-x"><table className="tbl big lite"><thead><tr><th>Client</th><th>Zone</th><th className="r">QoE</th><th>{cols === "t1" ? "Risque T1, oct." : "Risque de départ, nov."}</th><th className="r">Priorité</th><th>Action recommandée</th></tr></thead>
      <tbody>{rows.map((c, i) => { const r = cols === "t1" ? c.t1_score : c.churn_nov; return <tr key={c.msisdn} className="click" style={{ "--i": i } as any} onClick={() => onOpen(c.msisdn)}>
        <td><button className="lnk" onClick={(e) => { e.stopPropagation(); onOpen(c.msisdn); }} title={c.msisdn}>{tok(c.msisdn)}</button><small>{PRODUCT[c.product]} · {c.segment} · valeur {VALUE[c.value_band].toLowerCase()}</small></td>
        <td>{c.deleg_name ?? c.gov_name ?? "Inconnue"}{c.deleg_name && c.gov_name && <small>{c.gov_name}</small>}</td>
        <td className="r">{c.qoe === null ? <span className="mut">{c.qoe_state === "hors_service" ? "hors service" : "non noté"}</span> : <span className="qpill" style={{ "--g": gravColor(c.g_qoe) } as any}>{num(c.qoe, 0)}</span>}</td>
        <td>{r === null ? <span className="mut">n.é.</span> : <span className="risk"><i><b style={{ width: `${Math.max(2, 100 * r)}%` }} /></i>{pct(100 * r, 0)}</span>}</td>
        <td className="r"><b>{c.priority === null ? "n.é." : num(c.priority, 0)}</b></td>
        <td title={[c.action_label, c.pourquoi && cap(c.pourquoi)].filter(Boolean).join(". ")}>{c.action_label ? <span className="act" data-a={c.action}>{SHORT[c.action] ?? c.action_label}</span> : <span className="mut">Aucune</span>}{c.pourquoi && <small className="clip">{cap(c.pourquoi)}</small>}</td></tr>; })}</tbody></table></div>);
}

export function Pager({ page, size, total, set }: { page: number; size: number; total: number; set: (p: number) => void }) {
  const n = Math.max(1, Math.ceil(total / size));
  return <div className="pager"><button className="btn" disabled={page <= 1} onClick={() => set(page - 1)}>Précédents</button><span>Page {num(page)} sur {num(n)}, {num(total)} clients</span><button className="btn" disabled={page >= n} onClick={() => set(page + 1)}>Suivants</button></div>;
}

type Sort = "priority" | "qoe" | "churn" | "value" | "contacts" | "t1";
function List() {
  const { filters, zone, openClient, set, adv } = useStore(), geo = useGeo();
  const [sort, setSort] = useState<Sort>("priority"), [page, setPage] = useState(1), [q, setQ] = useState(""), [t, setT] = useState("");
  const zf = zoneFilter(zone.level, zone.id), base = { ...filterParams(filters), ...zf, q: t }, fp = { ...base, ...adv };
  useEffect(() => { const h = setTimeout(() => setT(q.trim()), 250); return () => clearTimeout(h); }, [q]);
  useEffect(() => setPage(1), [JSON.stringify(fp), sort]);
  const { data, error, stale, retry } = useApi<{ rows: CustomerRow[]; total: number }>(url("/api/customers", { ...fp, sort, page, size: 25 }));
  const zn = zone.level === "national" ? null : geo?.byId[zone.id]?.name ?? zone.id;
  return (
    <main className="page">
      <div className="page-h"><div><h1>Clients</h1><p>{zn ? <>Clients de {zn}. <button className="lnk" onClick={() => set({ zone: { level: "national", id: "tn" } })}>Voir tout le pays</button></> : "Tous les clients connus du BSS, jetons pseudonymisés."}</p></div>
        <div className="row wrap"><input className="inp" placeholder="Filtrer par jeton" aria-label="Filtrer par jeton client" value={q} onChange={(e) => setQ(e.target.value)} />
          <label className="sel"><span>Trier par</span><select value={sort} onChange={(e) => setSort(e.target.value as Sort)}><option value="priority">Priorité</option><option value="qoe">Score QoE le plus bas</option><option value="churn">Risque de churn, novembre</option><option value="value">Valeur</option><option value="contacts">Nombre de contacts</option><option value="t1">Risque T1, octobre</option></select></label>
          <button className="btn" onClick={() => askExport("clients", fp, "les clients évalués de cette liste")}><Download size={16} aria-hidden />Exporter</button></div></div>
      <SegPanel base={base} total={data?.total} />
      {error ? <Failure msg={error} retry={retry} /> : !data ? <Skeleton lines={12} h={30} /> : data.rows.length === 0 ? <Empty>Aucun client ne correspond. Élargir les filtres ou vérifier le jeton.</Empty> : <div data-stale={stale || undefined}><ClientTable rows={data.rows} onOpen={openClient} cols={sort === "t1" ? "t1" : "full"} /><Pager page={page} size={25} total={data.total} set={setPage} /></div>}
    </main>);
}

/** Décomposition du score : on part de 100, on retire la base puis chaque signal. */
function Waterfall({ c }: { c: any }) {
  const q = c.qoe, steps = [{ id: "base", label: "Client en service en octobre", points: 100 - q.base, poids: 100 - q.base, fait: `Seul un client en service peut encore partir : sans aucun signal, il garde ${q.base}` }, ...q.params];
  let run = 100;
  return (
    <div className="wf" role="table" aria-label="Décomposition du score QoE">
      {steps.map((s: any) => { const a = run, b = Math.max(0, run - (s.points ?? 0)); run = run - (s.points ?? 0); return (
        <div key={s.id} role="row" className={s.points ? "" : "nul"}><div role="cell" className="wf-l"><b>{s.label}</b><span>{s.fait}</span></div>
          <div role="cell" className="wf-t" style={{ "--lv": `${q.base}%` } as any}><i style={{ left: `${b}%`, width: `${Math.max(s.points ? 0.8 : 0.35, a - b)}%`, background: s.id === "base" ? "#b3b3b3" : s.points ? "#a5101f" : "#d0d0d0" }} /></div><div role="cell" className="wf-v">{s.points ? `−${num(s.points, 1)}` : "0"}<small>max {num(s.poids)}</small></div></div>); })}
      <div role="row" className="wf-tot"><div role="cell" className="wf-l"><b>Score QoE</b></div><div role="cell" className="wf-t" style={{ "--lv": `${q.base}%` } as any}><i style={{ left: 0, width: `${Math.max(0.6, q.score)}%`, background: gravColor(c.gravite) }} /></div><div role="cell" className="wf-v">{num(q.score, 1)}</div></div>
    </div>);
}

function Reasons({ rows }: { rows: any[] }) {
  const m = Math.max(...rows.map((r) => Math.abs(r.effet)), 0.01);
  return <ul className="reasons">{rows.map((r) => <li key={r.id}><div><b>{r.label}</b><span>{r.fait ?? "Pas de mesure détaillée"}</span></div><div className="div" aria-label={`${r.sens} le risque`}><i style={{ [r.effet > 0 ? "left" : "right"]: "50%", width: `${(48 * Math.abs(r.effet)) / m}%`, background: r.effet > 0 ? "#a5101f" : "#12867f" }} /></div><em>{r.sens} le risque</em></li>)}</ul>;
}

/** Jauge de probabilité : demi-cercle, repère au taux moyen de la ligne de produit. */
function GaugeP({ p, base, rang }: { p: number; base: number | null; rang: number | null }) {
  const at = (v: number, r: number) => { const a = Math.PI * (1 - Math.min(1, Math.max(0, v))); return [100 + r * Math.cos(a), 96 - r * Math.sin(a)]; };
  const arc = (v: number) => { const [x, y] = at(v, 80); return `M20,96 A80,80 0 0 1 ${x.toFixed(1)},${y.toFixed(1)}`; };
  const [a, b] = base === null ? [0, 0] : at(base, 68), [c, d] = base === null ? [0, 0] : at(base, 92);
  return <div className="gauge"><svg viewBox="0 0 200 106" role="img" aria-label={`Probabilité de churn ${num(100 * p, 1)} %`}><path d={arc(1)} className="g0" /><path d={arc(Math.max(0.005, p))} className="g1" />{base !== null && <line x1={a} y1={b} x2={c} y2={d} className="g2" />}<text x={100} y={90} textAnchor="middle">{num(100 * p, 1)} %</text></svg>
    <p>{rang !== null && <>Plus élevé que {num(Math.min(99, rang), 0)} % des clients de sa ligne. </>}{base !== null && <span className="mut">Trait noir : taux moyen de la ligne au test, {pct(100 * base, 1)}.</span>}</p></div>;
}

function Neighbours({ id }: { id: string }) {
  const { data: d, error } = useApi<any>(`/api/neighbours/${encodeURIComponent(id)}`), { go } = useStore();
  return <section><h2>Ce client et ses voisins de site</h2>{error ? <p className="err">{error}</p> : !d ? <Skeleton lines={3} /> : d.raison ? <p className="empty small">{d.raison}</p> : <>
    <table className="cmp"><thead><tr><th scope="col" /><th scope="col">Ce client</th><th scope="col">{num(d.n)} voisins</th></tr></thead><tbody>{d.rows.map((r: any) => { const k = r.client !== null && r.voisins !== null && r.client !== r.voisins ? (r.client - r.voisins) * r.sens > 0 : null; const u = (v: number | null) => (v === null ? "n.é." : `${num(v, 2)}${r.unit === "%" ? " %" : ""}`); return <tr key={r.label}><th scope="row">{r.label}</th><td className={k === false ? "worse" : k ? "best" : ""}>{u(r.client)}</td><td>{u(r.voisins)}</td></tr>; })}</tbody></table>
    <Hint>Voisins : clients évalués de la même ligne, rattachés au site <button className="lnk" onClick={() => go("site", d.site)}>{d.site}</button>. {pct(d.signal, 1)} d'entre eux ont un signal d'alerte. Trait rouge : moins bien que ses voisins.</Hint></>}</section>;
}

function Timeline({ c }: { c: any }) {
  const by = new Map<number, any>(c.months.map((m: any) => [m.m, m])), ks = Array.from({ length: 12 }, (_, i) => i + 1);
  const per = (m: number) => c.contacts.filter((k: any) => k.m === m), mob = c.product === "mobile";
  const [k, setK] = useState<"data" | "voix" | "rev">("data");
  return (
    <section><div className="sec-h"><h2>Parcours en 2026</h2><Seg label="Usage affiché" value={k} onChange={setK} options={[{ id: "data", label: "Data" }, ...(mob ? [{ id: "voix" as const, label: "Voix" }, { id: "rev" as const, label: "Recharges" }] : [])]} /></div>
      <Line cells={61} label="Usage mensuel du client" height={170} unit="" digits={0} x={ks.map((m) => cap(MOIS[m]))} ticks={ks.map((m, i) => ({ i, label: MOIS[m] }))} series={[{ name: "Indice, 100 = moyenne du client", color: "#000", values: ks.map((m) => by.get(m)?.[k] ?? null) }]} mark={{ v: 100, label: "sa moyenne" }} domain={[0, Math.max(150, ...ks.map((m) => by.get(m)?.[k] ?? 0)) * 1.08]} />
      <div className="tl" role="table" aria-label="État de la ligne et contacts par mois">
        <div role="row"><span role="rowheader">Ligne</span>{ks.map((m) => { const x = by.get(m); return <i role="cell" key={m} title={`${cap(MOIS[m])} : ${!x ? "pas de donnée" : x.churn ? "churn" : x.active ? "en service" : "hors service"}`} data-k={!x ? "na" : x.churn ? "churn" : x.active ? "on" : "off"}>{!x ? "" : x.churn ? "churn" : x.active ? "" : "arrêt"}</i>; })}</div>
        <div role="row"><span role="rowheader">Contacts</span>{ks.map((m) => { const x = per(m); return <i role="cell" key={m} data-k={x.length ? "ct" : "no"} title={x.map((z: any) => z.label ?? "motif non renseigné").join(", ")}>{x.length || ""}</i>; })}</div>
        {mob && <div role="row"><span role="rowheader">SOS</span>{ks.map((m) => <i role="cell" key={m} data-k={by.get(m)?.sos ? "sos" : "no"} title={by.get(m)?.sos ? "Achat de crédit SOS" : ""}>{by.get(m)?.sos ? "oui" : ""}</i>)}</div>}
      </div>
      {c.contacts.length > 0 ? <ul className="log">{c.contacts.slice(0, 8).map((k: any) => <li key={k.contact_id}><span>{dateFr(k.ts)}</span><b>{k.label ?? "Motif non renseigné dans le CRM"}</b><span>{k.family ? FAMILY[k.family] : ""}{k.src === "predit" ? " (prédit par T2)" : ""}</span></li>)}</ul> : <p className="empty small">Aucun contact avec le service client en 2026.</p>}
      <Hint>Les montants sont masqués : l'usage est montré en indice par rapport à la moyenne du client. Le BSS s'arrête {c.last_m === 10 ? "en octobre" : `en ${MOIS[c.last_m]}`}.</Hint>
    </section>);
}

function Sheet({ id }: { id: string }) {
  const { data: c, error, retry } = useApi<any>(`/api/customer/${encodeURIComponent(id)}`), { set, go } = useStore();
  const back = <button className="lnk back" onClick={() => set({ client: null })}><ArrowLeft size={16} aria-hidden />Liste des clients</button>;
  if (error) return <main className="page">{back}<Failure msg={error} retry={retry} /></main>;
  if (!c || c.msisdn !== id) return <main className="page">{back}<Skeleton lines={12} h={26} /></main>;
  const q = c.qoe, ev = q.state === "evalue", col = gravColor(c.gravite);
  return (
    <main className="page client">{back}
      <div className="cl-h"><div><h1 className="tok">{c.msisdn}</h1><p>{PRODUCT[c.product]}, {c.offer}, client depuis {num(c.tenure)} mois</p>
        <p className="row wrap">{c.site_code && <button className="btn" onClick={() => go("site", c.site_code)}><MapPin size={15} aria-hidden />Site {c.site_code}</button>}<span>{[c.deleg_name, c.gov_name].filter(Boolean).join(", ") || "Zone inconnue"}</span></p></div>
        <dl className="facts"><div><dt>Segment</dt><dd className="txt">{c.segment}</dd></div><div><dt>Valeur</dt><dd className="txt">{VALUE[c.value_band]}</dd></div><div><dt>Priorité</dt><dd>{num(c.priority, 1)}</dd></div><div><dt>Score global</dt><dd>{num(c.scores.global, 1)}</dd></div></dl></div>
      <section className="do"><div><h2>{c.action_label}</h2><p>{ev ? `Gravité QoE ${num(c.gravite, 0)} sur 100, rang de churn ${num(c.churn?.rang, 0)} sur 100, rang de valeur ${num(c.value_pct, 0)} sur 100.` : "Le score QoE et le risque de novembre ne portent que sur les clients en service en octobre."}</p></div>
        {ev && <button className="btn pri" onClick={() => askAction(c.action_label, c.msisdn, "client")}>{c.action.startsWith("r") ? <Phone size={16} aria-hidden /> : <Plus size={16} aria-hidden />}Créer l'action</button>}</section>
      <div className="cols">
        <div>
          <section><div className="sec-h"><h2>Score QoE</h2><span className="badge" style={ev ? { background: col, color: inkOn(col) } : undefined}>{ev ? `${num(q.score, 1)} sur 100` : q.state === "hors_service" ? "Hors service en octobre, non évalué" : "Non noté"}</span></div>
            {ev ? <Waterfall c={c} /> : <Empty>{q.state === "hors_service" ? "Cette ligne n'était pas en service en octobre. Le fichier T3 lui donne 100 par construction : ce n'est pas une excellente expérience, donc l'application ne l'affiche pas comme un score." : "Ce client fait partie du test T1, hors du périmètre du score QoE. Son risque de churn d'octobre est affiché à côté."}</Empty>}
            {ev && <Hint>Le score mesure la continuité de service, l'état d'usage et les contacts. Il ne mesure pas la qualité radio. {q.alerte ? `Sous ${q.base}, le niveau sans signal : au moins un signal d'alerte.` : `${q.base} : en service, aucun signal d'alerte.`}</Hint>}</section>
          <section><h2>Qualité mesurée par usage</h2><ul className="us">{c.usages.map((u: any) => <li key={u.id}><span>{u.label}</span>{u.score === null ? <em>{u.na ?? "non évalué, trop peu de mesures"}</em> : <><i><i style={{ width: `${u.score}%`, background: u.score < 65 ? "#a5101f" : "#000" }} /></i><b>{num(u.score, 0)}</b></>}</li>)}
            <li><span>Réseau du site</span>{c.scores.qos === null ? <em>site inconnu</em> : <><i><i style={{ width: `${c.scores.qos}%`, background: c.scores.qos < 90 ? "#a5101f" : "#000" }} /></i><b>{num(c.scores.qos, 0)}</b></>}</li><li><span>Comportement</span>{c.scores.comportemental === null ? <em>non évalué</em> : <><i><i style={{ width: `${c.scores.comportemental}%`, background: "#000" }} /></i><b>{num(c.scores.comportemental, 0)}</b></>}</li></ul>
            <Hint>Score global : 0,4 comportement, 0,2 réseau du site, 0,4 QoE, poids du cahier des charges.</Hint></section>
        </div>
        <div>
          <section><div className="sec-h"><h2>Risque de churn</h2><span className="badge dark">{c.churn ? pct(100 * c.churn.risque, 1) : c.t1 ? pct(100 * c.t1.score, 1) : "Non évalué"}</span></div>
            {c.churn && <><GaugeP p={c.churn.risque} base={c.churn.perf.base_rate} rang={c.churn.rang} /><h2>Les 3 facteurs principaux</h2><Reasons rows={c.churn.reasons.slice(0, 3)} />
              <Hint>{c.churn.modele}. Test septembre vers octobre : AUC {num(c.churn.perf.auc, 3)}, PR-AUC {num(c.churn.perf.pr_auc, 3)} pour {pct(100 * c.churn.perf.base_rate, 1)} de churn réel. Contribution de chaque groupe de variables ; association, pas causalité.</Hint></>}
            {c.t1 && <><GaugeP p={c.t1.score} base={null} rang={c.t1.rang} /><Hint>{c.t1.modele}, PR-AUC publique {num(c.t1.pr_auc, 3)}. Un autre modèle que celui de novembre : seul le score est disponible, sans détail par variable. Données : {c.t1.note}.</Hint></>}
            {!c.churn && !c.t1 && <Empty>Pas de risque calculé : la ligne était hors service en octobre.</Empty>}</section>
          <section><h2>Motif probable du prochain contact</h2>{c.next ? <><p className="next"><b>{c.next.label}</b> <span>{FAMILY[c.next.family]}</span></p>
            <p>{c.next.basis === "historique" ? `Son motif le plus fréquent en 2026 : ${num(c.next.k)} sur ${pl(c.next.n, "contact")}.` : `Aucun motif connu pour ce client. C'est le motif le plus fréquent des clients ${PRODUCT[c.product]} du segment ${c.segment.toLowerCase()} : ${num(c.next.k)} contacts sur ${num(c.next.n)}.`}</p>
            <Hint>Ce n'est pas un modèle. Vérifié sur {num(c.next.controle.n)} clients : le motif passé le plus fréquent annonce la bonne famille dans {pct(100 * c.next.controle.famille, 0)} des cas, contre {pct(100 * c.next.controle.base_famille, 0)} en répondant toujours la plus courante.</Hint></> : <Empty>Pas assez de contacts observés pour ce segment.</Empty>}</section>
          {c.incidents.length > 0 && <section><h2>Incidents du site depuis septembre</h2><ul className="log">{c.incidents.slice(0, 5).map((i: any, k: number) => <li key={k}><span>{dateFr(i.a)}</span><b>{i.sous_famille || i.famille}</b><span>{num(i.duree_h, 1)} h</span></li>)}</ul></section>}
        </div>
      </div>
      <div className="cols"><Neighbours id={id} /><section><h2>Ce que disent les trois épreuves</h2><table className="tbl"><tbody>
        <tr><td>T1, churn d'octobre</td><td>{c.t1 ? <b>{pct(100 * c.t1.score, 1)}</b> : <span className="mut">En attente : client hors du test T1</span>}</td></tr>
        <tr><td>T2, typologie prédite</td><td>{c.contacts.some((k: any) => k.src === "predit") ? <b>{c.contacts.find((k: any) => k.src === "predit").label}</b> : <span className="mut">{c.contacts.length ? "En attente : aucun de ses contacts n'est dans le test T2" : "Aucun contact en 2026"}</span>}</td></tr>
        <tr><td>T3, score QoE</td><td>{ev ? <b>{num(q.score, 1)} sur 100</b> : <span className="mut">{q.state === "hors_service" ? "Hors service en octobre, non évalué" : "En attente : client hors du périmètre T3"}</span>}</td></tr>
        <tr><td>Segment</td><td><b>{c.segment}</b><small>Valeur {VALUE[c.value_band].toLowerCase()}</small></td></tr></tbody></table></section></div>
      <Timeline c={c} />
    </main>);
}
export default function Clients() { const id = useStore((s) => s.client); return id ? <Sheet key={id} id={id} /> : <List />; }
