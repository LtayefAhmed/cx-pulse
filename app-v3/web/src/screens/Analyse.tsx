import { MapPin, MessageSquareText } from "lucide-react";
import { useEffect, useState } from "react";
import { url, useApi } from "../api";
import { cap, gravColor, inkOn, num, pct, pl, PRODUCT, qosPos, ramp, tok, VALUE } from "../fmt";
import { useGeo } from "../map/geo";
import { filterParams, openHash, useStore } from "../store";
import { Empty, Failure, Skeleton, Hint } from "../ui/bits";
import { Bars, Line } from "../ui/charts";
import { Pager } from "./Clients";

const page = (h1: string, p: React.ReactNode, right: React.ReactNode, body: React.ReactNode) => <main className="page"><div className="page-h"><div><h1>{h1}</h1><p>{p}</p></div><div className="row wrap">{right}</div></div>{body}</main>;

/** Gouvernorat commun aux écrans d'analyse : c'est la zone de la carte. */
function GovSelect() {
  const { zone, set } = useStore(), geo = useGeo();
  const g = zone.level === "gov" ? zone.id : zone.level === "deleg" ? zone.id.split(".")[0] : "";
  return <label className={"sel" + (g ? " on" : "")}><span>Gouvernorat</span><select value={g} onChange={(e) => set({ zone: e.target.value ? { level: "gov", id: e.target.value } : { level: "national", id: "tn" } })}><option value="">Tous</option>{geo?.gov.slice().sort((a, b) => a.name.localeCompare(b.name)).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></label>;
}
const useZone = () => { const { filters, zone } = useStore(); return { ...filterParams(filters), gov: zone.level === "gov" ? zone.id : zone.level === "deleg" ? zone.id.split(".")[0] : "" }; };

export function Insights() {
  const { set } = useStore(), { data: d, error, retry } = useApi<any>("/api/insights");
  const T: Record<string, string> = { alerte: "#a5101f", churn: "#f0641e", suivi: "#000" };
  return page("Aperçus", "Ce qui ressort ce mois-ci, calculé par des règles écrites sous chaque constat.", null,
    error ? <Failure msg={error} retry={retry} /> : !d ? <Skeleton lines={10} h={40} /> : <div className="ins">{d.cartes.map((c: any) => (
      <article key={c.id}><i style={{ background: T[c.ton] }} aria-hidden /><h2>{c.titre}</h2><p>{c.texte}</p><Hint>{c.regle} Source : {c.source}.</Hint>
        <div className="row wrap"><button className="btn" onClick={() => openHash(c.carte)}><MapPin size={15} aria-hidden />Voir sur la carte</button><button className="btn" onClick={() => set({ screen: "agents", ask: c.question })}><MessageSquareText size={15} aria-hidden />Demander aux agents</button></div></article>))}</div>);
}

export function Risk() {
  const { openClient } = useStore(), z = useZone();
  const [s, setS] = useState(30), [q, setQ] = useState(30), [pg, setPg] = useState(1);
  useEffect(() => { const h = setTimeout(() => setQ(s), 180); return () => clearTimeout(h); }, [s]);
  useEffect(() => setPg(1), [q, JSON.stringify(z)]);
  const { data: d, error, stale, retry } = useApi<any>(url("/api/risk", { ...z, seuil: q / 100, page: pg }));
  return page("Recherche de risque", "Clients en service en octobre, risque de churn de novembre. Le modèle n'apprend que sur des mois antérieurs.", <GovSelect />,
    error ? <Failure msg={error} retry={retry} /> : !d ? <Skeleton lines={12} h={28} /> : <div data-stale={stale || undefined}>
      <div className="cols"><section><h2>Répartition des probabilités</h2>
        <div className="hist" role="img" aria-label="Nombre de clients par tranche de probabilité">{d.tranches.map((t: any) => { const m = Math.max(...d.tranches.map((x: any) => x.n), 1), on = t.de >= q / 100 - 1e-9; return <div key={t.de} data-on={on || undefined}><b>{num(t.n)}</b><i style={{ height: `calc((100% - 58px) * ${Math.max(t.n ? 0.015 : 0, Math.sqrt(t.n / m)).toFixed(3)})` }} /><span>{num(100 * t.de)} à {num(100 * t.a)} %</span></div>; })}</div>
        <Hint>Tranches inégales, hauteur en racine carrée pour garder visibles les petits effectifs. En orange : tranches entièrement au-dessus du seuil.</Hint></section>
        <section><h2>Seuil de probabilité</h2><label className="rng big"><span>Au moins <b>{s} %</b></span><input type="range" min={1} max={90} value={s} onChange={(e) => setS(Number(e.target.value))} /></label>
          <dl className="facts"><div><dt>Clients au-dessus</dt><dd>{num(d.au_dessus)}</dd></div><div><dt>Départs attendus</dt><dd>{num(d.departs_au_dessus, 1)}</dd></div><div><dt>Haute valeur</dt><dd>{num(d.haute_valeur)}</dd></div></dl>
          <p>{d.part_departs === null ? "Départs non évalués." : `En appelant ces ${pl(d.au_dessus, "client")} sur ${num(d.n)}, on couvre ${pct(d.part_departs, 1)} des départs attendus.`}</p><Hint>{d.note}</Hint></section></div>
      <section><h2>Clients les plus à risque</h2>{d.rows.length === 0 ? <Empty>Aucun client au-dessus de {q} %. Baisser le seuil ou élargir les filtres.</Empty> : <><div className="scroll-x"><table className="tbl big"><thead><tr><th>Client</th><th className="r">Probabilité</th><th>Raison principale</th><th>Ligne</th><th>Segment</th><th>Valeur</th><th>Zone</th><th className="r">QoE</th><th>Action recommandée</th></tr></thead>
        <tbody>{d.rows.map((c: any) => <tr key={c.msisdn} className="click" onClick={() => openClient(c.msisdn)}><td><button className="lnk" title={c.msisdn} onClick={(e) => { e.stopPropagation(); openClient(c.msisdn); }}>{tok(c.msisdn)}</button></td><td className="r"><b>{pct(100 * c.churn_nov, 1)}</b></td><td>{c.raison ?? <span className="mut">Aucun facteur aggravant</span>}</td><td>{PRODUCT[c.product]}</td><td>{c.segment}</td><td>{VALUE[c.value_band]}</td><td>{c.zone ?? "Inconnue"}</td><td className="r"><i className="dot" style={{ background: gravColor(c.g_qoe) }} />{num(c.qoe, 1)}</td><td>{c.action_label}</td></tr>)}</tbody></table></div><Pager page={pg} size={20} total={d.total} set={setPg} /></>}</section></div>);
}

export function Diagnostic() {
  const { openClient, go, set } = useStore(), z = useZone(), { data: d, error, stale, retry } = useApi<any>(url("/api/diagnostic", z));
  const C: Record<string, string> = { sain: "#d9efe4", client: "#fbe3a1", reseau: "#a5101f", resilient: "#e3e3e3" };
  const cell = (id: string) => { const c = d.cases.find((x: any) => x.id === id); return (
    <section key={id} style={{ background: C[id], color: id === "reseau" ? "#fff" : "#000" }}><h2>{c.label}</h2><p className="dg-n"><b>{num(c.n)}</b> clients, {pct(c.part, 1)}</p><p>{c.texte}.</p><p>Risque de churn moyen : <b>{pct(c.risque, 1)}</b></p>
      {c.exemples.length > 0 && <p className="ex">Exemples : {c.exemples.slice(0, 3).map((e: any) => <button key={e.msisdn} className="lnk" title={e.msisdn} onClick={() => openClient(e.msisdn)}>{tok(e.msisdn)}</button>)}</p>}</section>); };
  return page("Diagnostic", "Le problème vient-il du client ou du réseau ? On croise le signal d'alerte du client et le score réseau de son site.", <><GovSelect /><button className="btn" onClick={() => set({ screen: "agents", ask: "Quels sites faut-il réparer en premier ?" })}><MessageSquareText size={15} aria-hidden />Demander aux agents</button></>,
    error ? <Failure msg={error} retry={retry} /> : !d ? <Skeleton lines={12} h={30} /> : d.n === 0 ? <Empty>Aucun client évalué avec ces filtres.</Empty> : <div data-stale={stale || undefined}>
      <div className="rule"><b>Une règle, pas une preuve de cause</b><p>Signal : score QoE sous {d.niveaux.mobile} en mobile ou {d.niveaux.maxbox} en Maxbox. Site faible : score réseau de novembre sous {num(d.seuil)}. {pl(d.sans_site, "client")} sans site connu, hors tableau.</p></div>
      <div className="dg"><span /><b>Site au-dessus de {num(d.seuil)}</b><b>Site sous {num(d.seuil)}</b><b className="v">Aucun signal</b>{cell("sain")}{cell("resilient")}<b className="v">Signal d'alerte</b>{cell("client")}{cell("reseau")}</div>
      <p className="dg-l">Part de clients avec signal : <b>{pct(d.part_signal_site_faible, 1)}</b> sur les sites faibles, <b>{pct(d.part_signal_site_bon, 1)}</b> sur les autres. {d.part_signal_site_faible !== null && d.part_signal_site_bon !== null && (Math.abs(d.part_signal_site_faible - d.part_signal_site_bon) < 1.5 ? "L'écart est faible : le réseau du site explique peu les signaux d'alerte." : d.part_signal_site_faible > d.part_signal_site_bon ? "Les signaux sont plus fréquents sur les sites faibles ; c'est une association." : "Les signaux ne sont pas plus fréquents sur les sites faibles.")}</p>
      <section><h2>Sites faibles qui concentrent le plus de clients avec signal</h2>{d.sites.length === 0 ? <Empty>Aucun site sous le seuil dans ce périmètre.</Empty> : <div className="scroll-x"><table className="tbl big"><thead><tr><th>Site</th><th>Zone</th><th className="r">Score réseau</th><th className="r">Clients évalués</th><th className="r">Avec signal</th><th>Cause probable</th></tr></thead><tbody>{d.sites.map((s: any) => <tr key={s.id} className="click" onClick={() => go("site", s.id)}><td><button className="lnk">{s.id}</button></td><td>{s.zone ?? "Inconnue"}</td><td className="r"><b className="pill" style={{ background: ramp(qosPos(s.qos)), color: inkOn(ramp(qosPos(s.qos))) }}>{num(s.qos, 1)}</b></td><td className="r">{num(s.clients)}</td><td className="r"><b>{num(s.avec_signal)}</b></td><td>{s.cause}</td></tr>)}</tbody></table></div>}</section></div>);
}

export function Segments() {
  const { set, filters } = useStore(), z = useZone(), { data: d, error, stale, retry } = useApi<any>(url("/api/segments", { ...z, segment: "" }));
  return page("Segments", "Sept profils de comportement, construits sur l'usage, les recharges et l'ancienneté. Un client n'a qu'un segment.", <GovSelect />,
    error ? <Failure msg={error} retry={retry} /> : !d ? <Skeleton lines={12} h={30} /> : <div data-stale={stale || undefined}>
      <div className="cols"><section><h2>Taille des segments</h2><Bars rows={d.rows.map((r: any) => ({ key: r.segment, label: r.segment, v: r.n, text: `${num(r.n)} (${pct(r.part, 0)})` }))} /></section>
        <section><h2>Départs attendus en novembre</h2><Bars rows={d.rows.filter((r: any) => r.departs !== null).map((r: any) => ({ key: r.segment, label: r.segment, v: r.departs, color: "#a5101f", text: num(r.departs) }))} /><Hint>Hors service : pas de risque calculé, la ligne est déjà arrêtée.</Hint></section></div>
      <section><h2>Qui ils sont et quoi faire</h2><div className="scroll-x"><table className="tbl big"><thead><tr><th>Segment</th><th className="r">Risque moyen</th><th className="r">Avec signal</th><th className="r">Haute valeur</th><th className="r">Mobile</th><th className="r">Contacts pour 1 000, 3 mois</th><th>Motif le plus fréquent</th><th>Action proposée</th><th /></tr></thead>
        <tbody>{d.rows.map((r: any) => <tr key={r.segment}><td><b>{r.segment}</b><small>{cap(r.definition)}</small></td><td className="r"><b>{pct(r.risque, 1)}</b></td><td className="r">{pct(r.signal, 1)}</td><td className="r">{pct(r.haute, 0)}</td><td className="r">{pct(r.mobile, 0)}</td><td className="r">{num(r.contacts)}</td><td>{r.motif ?? "Non évalué"}</td><td>{r.action}</td><td><button className="btn" onClick={() => set({ filters: { ...filters, segment: r.segment }, screen: "clients", client: null })}>Voir les clients</button></td></tr>)}</tbody></table></div></section></div>);
}

export function Model() {
  const { data: d, error, retry } = useApi<any>("/api/model");
  return page("Fiche modèle", "Churn de novembre, le modèle utilisé par la carte, la recherche de risque et les priorités. LightGBM, un par ligne de produit.", null,
    error ? <Failure msg={error} retry={retry} /> : !d ? <Skeleton lines={14} h={28} /> : <>
      <div className="cols">{(["mobile", "maxbox"] as const).map((p) => { const c = d.lignes[p]; return <section key={p}><h2>{PRODUCT[p]}</h2>
        <dl className="facts"><div><dt>PR-AUC</dt><dd>{num(c.pr_auc, 3)}</dd></div><div><dt>ROC-AUC</dt><dd>{num(c.auc, 3)}</dd></div><div><dt>Taux de base</dt><dd>{pct(100 * c.base_rate, 1)}</dd></div><div><dt>Lift, 10 % du haut</dt><dd>{c.lift10 === null ? "n.é." : `× ${num(c.lift10, 1)}`}</dd></div><div><dt>Churn capté</dt><dd>{pct(c.capture10, 0)}</dd></div><div><dt>Clients testés</dt><dd>{num(c.n_test)}</dd></div></dl>
        <p>En n'appelant que les 10 % les plus à risque, on touche {pct(c.capture10, 0)} des clients réellement partis. PR-AUC à comparer au taux de base, {num(c.base_rate, 3)}, ce que ferait un tri au hasard.</p>
        <Hint>Validation : {c.test}. Aucune donnée du mois prédit.</Hint>
        <Line label={`Prédit et observé par groupe de risque, ${PRODUCT[p]}`} height={170} unit="%" x={c.deciles.map((x: any) => `Groupe ${x.d}`)} ticks={[0, 3, 6, 9].map((i) => ({ i, label: `Groupe ${i + 1}` }))} series={[{ name: "Prédit", color: "#d95f00", values: c.deciles.map((x: any) => 100 * x.pred) }, { name: "Observé en octobre", color: "#000", values: c.deciles.map((x: any) => 100 * x.obs) }]} />
        <h2 style={{ marginTop: 18 }}>Ce qui pousse le risque</h2><Bars max={100} rows={c.facteurs.map((f: any) => ({ key: f.id, label: f.label, v: f.part, text: pct(f.part, 0) }))} /><Hint>Premier facteur aggravant chez les {num(c.n_haut_risque)} clients du décile le plus à risque. Contribution au modèle, pas une cause.</Hint></section>; })}</div>
      <section><h2>Les autres modèles</h2><div className="scroll-x"><table className="tbl big"><thead><tr><th>Modèle</th><th>Mesure</th><th>À savoir</th></tr></thead><tbody>
        <tr><td><b>T1, churn d'octobre</b></td><td>PR-AUC publique {num(d.t1.public_pr_auc, 4)}, validation {num(d.t1.validation_pr_auc, 4)}</td><td>Clients du test T1 seulement ; {d.t1.note}</td></tr>
        <tr><td><b>T2, typologie des contacts</b></td><td>F1 pondéré public {num(d.t2.public_f1, 4)}</td><td>{cap(d.t2.data)}</td></tr>
        <tr><td><b>T3, score QoE</b></td><td>Pearson {num(d.t3.pearson, 4)}, Spearman {num(d.t3.spearman, 4)}, public</td><td>Formule fixe, sans apprentissage ; elle utilise le mois à expliquer</td></tr>
        {d.site?.auc && <tr><td><b>Site sous 90 la semaine suivante</b></td><td>Brier {num(d.site.brier, 4)}, contre {num(d.site.brier_naif, 4)} en reconduisant l'état de la semaine</td><td>L'état d'un site change peu d'une semaine à l'autre</td></tr>}</tbody></table></div></section></>);
}
