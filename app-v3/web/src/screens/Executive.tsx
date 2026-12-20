import { ArrowDown, ArrowUp } from "lucide-react";
import { useState } from "react";
import { post, url, useApi } from "../api";
import { useGeo } from "../map/geo";
import { cap, dateFr, gradeColor, MOIS, num, pct, signed } from "../fmt";
import { filterParams, useStore } from "../store";
import { Empty, Failure, Seg, Skeleton, Hint } from "../ui/bits";
import { Line } from "../ui/charts";

const COL: [string, string][] = [["voix", "Voix"], ["data", "Data"], ["video", "Streaming"], ["acces", "Accès"], ["qoe", "QoE"], ["glob", "Global"]];

export default function Executive() {
  const { filters, zone, go, set, meta } = useStore(), geo = useGeo();
  const g = zone.level === "gov" ? zone.id : zone.level === "deleg" ? zone.id.split(".")[0] : "";
  const { data: d, error, stale, retry } = useApi<any>(url("/api/executive", { ...filterParams(filters), gov: g }));
  const [gran, setGran] = useState<"jour" | "semaine" | "mois">("semaine");
  if (error) return <main className="page"><Failure msg={error} retry={retry} /></main>;
  if (!d) return <main className="page"><Skeleton lines={16} h={26} /></main>;
  const t = d.tete, name = g ? geo?.byId[g]?.name ?? g : "Tunisie";
  return (
    <main className="page exec" data-stale={stale || undefined}>
      <div className="page-h"><div><h1>{name}, {d.mois} 2026</h1><p>{g ? <button className="lnk" onClick={() => set({ zone: { level: "national", id: "tn" } })}>Voir tout le pays</button> : "Scores, tendance, prédictions et plan d'action sur un seul écran."}</p></div>
        <dl className="facts head"><div><dt>Score client global</dt><dd>{num(t.global, 1)}</dd></div><div><dt>Comportement × 0,4</dt><dd>{num(t.comportemental, 1)}</dd></div><div><dt>Réseau × 0,2</dt><dd>{num(t.qos, 1)}</dd></div><div><dt>QoE × 0,4</dt><dd>{num(t.qoe, 1)}</dd></div><div><dt>Départs attendus</dt><dd>{num(t.departs)}</dd></div></dl></div>

      <div className="usages">{d.usages.map((u: any) => <section key={u.id} data-ne={u.score === null || undefined}>
        <h2>{u.label}</h2><p className="us-s"><b>{num(u.score, 0)}</b>{u.score !== null && <span>sur 100</span>}<em style={{ background: gradeColor(u.score), color: "#000" }}>{u.grade ?? "Non évalué"}</em></p>
        {u.score !== null ? <p>{u.delta !== null && <span className={u.delta < 0 ? "down" : "up"}>{u.delta < 0 ? <ArrowDown size={13} aria-hidden /> : <ArrowUp size={13} aria-hidden />}{signed(u.delta, 1)} point début décembre.</span>}{" "}{pct(u.sous65, 1)} sous 65, couverture {pct(u.couverture, 0)}</p> : <p>{u.note}</p>}
        {u.score !== null && <small>{u.note}</small>}</section>)}</div>

      <div className="cols wide-r">
        <section><h2>Score par ligne de produit et usage</h2>
          <div className="scroll-x"><table className="matrix"><thead><tr><th />{COL.map(([k, l]) => <th key={k} scope="col">{l}</th>)}</tr></thead><tbody>{d.matrice.map((r: any) => <tr key={r.ligne}><th scope="row">{r.ligne}</th>{COL.map(([k]) => { const c = r.cells[k], v = c?.score; const bg = k === "qoe" || k === "glob" ? (c ? "#ededed" : "#f5f5f5") : gradeColor(v); return <td key={k} style={{ background: c ? bg : "#f5f5f5", color: "#000" }} title={c ? `${num(c.n)} clients` : "Usage non observé ou trop peu de mesures"}>{c ? num(v, 0) : <span className="mut">n.é.</span>}</td>; })}</tr>)}</tbody></table></div>
          <Hint>n.é. : usage non observé, ni 0 ni 100. QoE : score T3, au plus {meta!.niveaux.mobile} pour un mobile en service et {meta!.niveaux.maxbox} pour une Maxbox ; il ne se lit pas sur la grille des usages.</Hint>
      <table className="tbl"><caption>Avant, pendant, après : moyennes sur 14 jours de part et d'autre, national</caption><thead><tr><th>Période</th><th className="r">Avant</th><th className="r">Pendant</th><th className="r">Après</th><th className="r">Trafic data</th></tr></thead><tbody>{d.evenements.map((e: any) => <tr key={e.id}><td>{e.label}<small>{dateFr(e.a)} au {dateFr(e.b)}</small></td><td className="r">{num(e.avant, 1)}</td><td className="r">{num(e.pendant, 1)}</td><td className="r">{num(e.apres, 1)}</td><td className="r">{e.trafic === null ? "n.é." : `${signed(e.trafic, 1)} %`}</td></tr>)}</tbody></table></section>
        <Trend d={d} gran={gran} setGran={setGran} name={name} />
      </div>

      <section><div className="sec-h"><h2>Plan d'action réseau, par région</h2><Hint>{d.plan_rule}</Hint></div><Hint>{d.plan_text}</Hint>
        <div className="scroll-x"><table className="tbl big"><thead><tr><th className="r">Rang</th><th>Zone</th><th className="r">Clients impactés</th><th className="r">Sites sous 90</th><th className="r">Score de ces sites</th><th className="r">Récurrence</th><th>Action proposée</th><th className="r">P</th><th>Statut</th></tr></thead>
          <tbody>{d.plan.map((p: any, i: number) => <tr key={p.id}><td className="r">{i + 1}</td><td><button className="lnk" onClick={() => go("gov", p.id)}>{p.name}</button></td><td className="r">{num(p.impactes)}</td><td className="r">{num(p.sites_sous)} / {num(p.sites)}</td><td className="r">{num(p.qos_sous, 1)}</td><td className="r">{num(p.recurrence, 1)} sem. / 4</td><td>{p.action_label ?? "Surveiller"}<small>{p.cause}</small></td><td className="r"><b>{num(p.p, 0)}</b></td><td><Validate p={p} /></td></tr>)}</tbody></table></div></section>
      <Created />

      <Predictive d={d} meta={meta!} />
    </main>);
}

/** Validation humaine d'une ligne du plan, enregistrée avec les actions de l'équipe. */
function Validate({ p }: { p: any }) {
  const { dialog, set } = useStore(), { data } = useApi<any[]>(`/api/actions?v=${dialog ? 1 : 0}&t=${useStore.getState().toast ?? ""}`), a = data?.find((x) => x.type === "région" && x.cible === p.name), titre = p.action_label ?? "Surveiller";
  if (a) return <span className="okv">{a.statut}<small>{dateFr(a.cree.slice(0, 16))}</small></span>;
  return <button className="btn" onClick={() => set({ dialog: { title: "Valider cette action ?", confirm: "Valider", body: `${titre}. Cible : ${p.name}, ${num(p.impactes)} clients rattachés à un site sous 90. Votre validation est enregistrée dans le plan d'action.`, run: async () => { await post("/api/actions", { titre, cible: p.name, type: "région", n: p.impactes, statut: "Validée", confirm: true }); return `Action validée pour ${p.name}`; } } })}>À valider</button>;
}

function Trend({ d, gran, setGran, name }: { d: any; gran: "jour" | "semaine" | "mois"; setGran: (g: any) => void; name: string }) {
  const raw = d.tendance as { d: string; qos: number }[];
  const pts: { k: string; v: number; a: string; b: string }[] = [];
  if (gran === "jour") raw.forEach((r) => pts.push({ k: r.d, v: r.qos, a: r.d, b: r.d }));
  else {
    const G = new Map<string, { s: number; n: number; a: string; b: string }>();
    for (const r of raw) { const x = new Date(r.d + "T12:00"); const key = gran === "mois" ? r.d.slice(0, 7) : new Date(x.getTime() - ((x.getDay() + 6) % 7) * 864e5).toISOString().slice(0, 10); const o = G.get(key) ?? { s: 0, n: 0, a: r.d, b: r.d }; o.s += r.qos; o.n++; o.b = r.d; G.set(key, o); }
    for (const [k, o] of G) if (gran === "mois" || o.n >= 5) pts.push({ k, v: o.s / o.n, a: o.a, b: o.b });
  }
  const fc = gran === "semaine" && d.prevision.valeurs ? (d.prevision.valeurs as number[]) : [];
  const n = pts.length, x = pts.map((p) => gran === "mois" ? cap(MOIS[Number(p.k.slice(5, 7))]) : gran === "semaine" ? `Semaine du ${dateFr(p.k)}` : dateFr(p.k)).concat(fc.map((_, i) => `Prévision, semaine +${i + 1}`));
  const seen = new Set<string>(), ticks = pts.flatMap((p, i) => { const m = p.a.slice(5, 7); if (seen.has(m)) return []; seen.add(m); return [{ i, label: MOIS[Number(m)] }]; }).filter((_, i) => gran !== "mois" || i >= 0);
  const at = (day: string, end = false) => { let r = 0; pts.forEach((p, i) => { if ((end ? p.a : p.b) <= day || (!end && p.a <= day)) r = i; }); return r; };
  const bands = gran === "mois" ? [] : d.evenements.map((e: any) => ({ from: at(e.a), to: Math.max(at(e.b, true), at(e.a)), label: e.label }));
  return (
    <section><div className="sec-h"><h2>Score réseau, KPI radio</h2><Seg label="Pas de temps" value={gran} onChange={setGran} options={[{ id: "jour", label: "Jour" }, { id: "semaine", label: "Semaine" }, { id: "mois", label: "Mois" }]} /></div>
      <Line label={`Score réseau, ${name}`} height={innerWidth > 1080 ? 372 : 235} x={x} ticks={ticks} bands={bands} future={fc.length ? n - 1 : undefined} margin={fc.length && d.prevision.mae ? fc.map((v, i) => ({ i: n + i, v, e: d.prevision.mae })) : undefined} digits={1}
        series={[{ name: "Observé", color: "#000", values: [...pts.map((p) => p.v), ...fc.map(() => null)] }, ...(fc.length ? [{ name: "Prévision à 4 semaines", color: "#d95f00", dash: true, values: [...pts.map((p, i) => (i === n - 1 ? p.v : null)), ...fc] }] : [])]} />
      <Hint>Prévision : {d.prevision.methode}. Bande orange : erreur absolue moyenne mesurée au test, ± {num(d.prevision.mae, 2)} point sur {num(d.prevision.n_test)} prévisions ; ce n'est pas un intervalle garanti. Les KPI commencent le 14 février.</Hint>
    </section>);
}

function Predictive({ d, meta }: { d: any; meta: any }) {
  const p = d.predictifs, R = p.rec, s = meta.forecast.site;
  const row = (l: string, a: string, o: string, e: string) => <tr key={l}><td>{l}</td><td className="r"><b>{a}</b></td><td className="r">{o}</td><td>{e}</td></tr>;
  return (
    <section><h2>Indicateurs prédits et observés</h2>
      <div className="scroll-x"><table className="tbl big"><thead><tr><th>Indicateur</th><th className="r">Prédit</th><th className="r">Observé</th><th>Performance sur la période test</th></tr></thead><tbody>
        {row("Taux de churn, octobre", pct(p.churn.pred, 2), pct(p.churn.obs, 2), `${num(p.churn.n)} clients, modèle appris jusqu'en août. AUC mobile ${num(p.cards.mobile.auc, 3)}, Maxbox ${num(p.cards.maxbox.auc, 3)}`)}
        {row("Contacts pour 1 000 clients, novembre", `${num(R.taux.pred_nov, 1)} ‰`, `${num(R.taux.obs_nov, 1)} ‰`, `Méthode : ${R.taux.methode}. Erreur moyenne ${num(R.taux.mae, 1)} ‰, contre ${num(R.taux.mae_autre, 1)} ‰ avec ${R.taux.autre}`)}
        {row("Clients qui recontactent dans le mois, novembre", pct(R.reiteration.pred_nov, 1), pct(R.reiteration.obs_nov, 1), `Méthode : ${R.reiteration.methode}. Erreur moyenne ${num(R.reiteration.mae, 1)} points, contre ${num(R.reiteration.mae_autre, 1)} avec ${R.reiteration.autre}`)}
        {s && s.auc && row("Sites sous 90 la semaine suivante", pct(s.pred_rate, 1), pct(s.obs_rate, 1), `LightGBM par site et semaine. AUC ${num(s.auc, 3)}, erreur de Brier ${num(s.brier, 4)}, contre ${num(s.brier_naif, 4)} en reconduisant l'état de la semaine`)}
      </tbody></table></div><Hint>Aucune prévision n'est certaine. Quand la méthode naïve fait mieux, l'application le dit.</Hint></section>);
}

function Created() {
  const [n, setN] = useState(0), { dialog, set } = useStore();
  const { data } = useApi<any[]>(`/api/actions?r=${n}${dialog ? "" : "&o=" + (useStore.getState().toast ?? "")}`);
  const upd = async (id: number, statut: string) => { try { await post(`/api/actions/${id}`, { statut }, "PATCH"); setN(Date.now()); } catch (e: any) { set({ toast: e.message }); } };

  return (
    <section><h2>Actions créées par l'équipe</h2>{!data ? <Skeleton lines={2} /> : data.length === 0 ? <Empty>Aucune action pour l'instant. Le bouton « Créer une action » existe sur la carte, la fiche client, les priorités et dans l'assistant.</Empty> :
      <div className="scroll-x"><table className="tbl big"><thead><tr><th>Action</th><th>Cible</th><th className="r">Clients</th><th>Créée</th><th>Statut</th></tr></thead><tbody>{data.slice(0, 12).map((a) => <tr key={a.id}><td>{a.titre}</td><td>{a.cible}</td><td className="r">{a.n ? num(a.n) : ""}</td><td>{dateFr(a.cree.slice(0, 16))}</td><td><select className="st" aria-label={`Statut de ${a.titre}`} value={a.statut} onChange={(e) => upd(a.id, e.target.value)}>{["À valider", "Validée", "En cours", "Terminée"].map((s) => <option key={s}>{s}</option>)}</select></td></tr>)}</tbody></table></div>}</section>);
}

