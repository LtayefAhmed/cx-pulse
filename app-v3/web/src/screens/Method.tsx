import { num, pct } from "../fmt";
import { useStore } from "../store";
import { Line } from "../ui/charts";

export default function Method() {
  const meta = useStore((s) => s.meta)!, q = meta.quality.clients, s = meta.quality.sites, c = meta.churn_cards, n = meta.next_reason, f = meta.forecast, M = meta.models, t3 = M.t3;
  const Q: [string, string, string][] = [
    ["BSS, client et mois", `${num(q.bss_lignes)} lignes`, `${num(q.bss_clients)} clients, ${num(q.bss_doublons_client_mois)} doublon, site manquant sur ${pct(100 * q.bss_site_manquant, 1)} des lignes`],
    ["Client vers site", pct(100 * q.clients_avec_site, 1), `${pct(100 * q.clients_site_dans_inventaire, 1)} de ces sites sont dans l'inventaire`],
    ["Client vers gouvernorat", pct(100 * q.clients_avec_gouvernorat, 1), `${pct(100 * q.clients_avec_delegation, 1)} rattachés à une délégation`],
    ["Contacts", num(q.contacts), `${num(q.contacts_doublons)} doublon, ${num(q.contacts_hors_2026)} hors 2026 écartés, client connu pour ${pct(100 * q.contacts_client_connu, 1)}`],
    ["Typologie des contacts", `${num(q.contacts_typologie.observe)} observées`, `${num(q.contacts_typologie.predit)} prédites par T2, ${num(q.contacts_typologie.inconnu)} non renseignées`],
    ["Inventaire des sites", num(s.sites_inventaire), `${num(s.sites_avec_coordonnees)} avec coordonnées, ${num(s.sites_avec_delegation)} placés dans une délégation`],
    ["KPI radio", `${num(s.sites_avec_kpi)} sites`, `${num(s.sites_kpi_dans_inventaire)} retrouvés dans l'inventaire`],
    ["Incidents et sites", num(s.incidents_x_sites), `${pct(100 * s.incidents_site_dans_inventaire, 1)} des sites retrouvés dans l'inventaire`],
    ["Couverture SmartCare", pct(100 * q.qoe_clients_avec_smartcare, 1), "des clients évalués ont au moins un relevé voix ou data"],
  ];
  return (
    <main className="page method">
      <div className="page-h"><div><h1>Méthode et qualité des données</h1><p>Ce que chaque chiffre veut dire, d'où il vient et jusqu'où on peut s'y fier.</p></div></div>
      <div className="cols"><div>
        <section><h2>Score QoE</h2><p>Une formule fixe, sans apprentissage. Elle mesure la continuité de service, l'état d'usage et les contacts avec le service client. Elle ne mesure pas la qualité radio.</p>
          <pre>{`Mobile  100 − (${t3.mobile.base} + ${t3.mobile.quiet} × ligne silencieuse\n               + ${t3.mobile.c_nov} × contact en nov. + ${t3.mobile.c_oct} × contact en oct.)\nMaxbox  100 − (${t3.maxbox.base} + ${t3.maxbox.late} × box en retard\n               + ${t3.maxbox.c_any} × contact en oct. ou nov.)`}</pre>
          <p>Contre le churn de novembre, sur le classement public : Pearson {num(t3.public.pearson, 4)}, Spearman {num(t3.public.spearman, 4)}. Le score privé sera sans doute plus bas, car plusieurs poids ont été choisis sur ce classement.</p>
          <p><b>Hors service.</b> Le fichier T3 donne 100 aux clients hors service en octobre, car ils ne peuvent plus partir en novembre. L'application les affiche « hors service, non évalué » et les retire de toutes les moyennes.</p></section>
        <section><h2>Pourquoi un signal d'alerte et pas le seuil de 65</h2><p>Le cahier des charges propose 65 à titre indicatif. Dans notre formule, un client en service sans aucun problème repéré garde {meta.niveaux.mobile} en mobile et {meta.niveaux.maxbox} en Maxbox. Avec 65, tous les mobiles seraient rouges et presque aucune Maxbox : la carte montrerait le mélange des produits, pas l'expérience.</p><p>La carte montre donc la part de clients avec au moins un signal d'alerte, c'est-à-dire un score sous le niveau sans signal de leur ligne. Ce signal étant plus rare, les repères de couleur sont resserrés à 5, 10 et 20 %, au lieu de 10, 20 et 35 %.</p></section>
        <section><h2>Score réseau</h2><p>Chaque KPI journalier de cellule est classé bon (100), dégradé (50) ou mauvais (0) selon les seuils du dictionnaire. Les notes sont moyennées par famille, puis pondérées.</p>
          <ul className="plain">{meta.familles.map((x) => <li key={x.id}><span>{x.label}</span><b>{x.poids} %</b></li>)}</ul>
          <p>Un site est à surveiller sous {num(meta.seuil_qos)}, la limite basse de la note « Très bonne ». La cause probable est la famille qui coûte le plus de points ; un débit faible compte comme saturation si la charge dépasse 60 %, comme couverture si le CQI est sous 8. Le délai de service 5G est écarté : son unité dans le fichier ne correspond pas au seuil.</p></section>
        <section><h2>Usages SmartCare</h2><p>Voix : établissement et coupures. Data : latence (50 et 100 ms) et débit, relatif à la médiane de la ligne de produit. Accès Maxbox : jours avec trafic et débit. Poids du cahier des charges, ramenés à 100 sur les mesures présentes. Le streaming reste non évalué : l'attente initiale n'est presque jamais renseignée et le compteur de blocage est nul.</p></section>
        <section><h2>Valeur, segment et priorité</h2><p>Les montants étant masqués, la valeur est un rang : revenu moyen sur 3 mois pour le mobile, volume data pour la Maxbox, dont la facturation n'est pas dans l'extrait. Haute : 20 % du haut. Moyenne : les 30 % suivants.</p>
          <p>Segment, dans l'ordre : hors service ; nouveau, 6 mois ou moins ; en rupture, usage divisé par deux ou plus sur 3 mois ; dépendant SOS, achats sur au moins 3 mois sur 6 ; en baisse, moins de 80 % ; en croissance, plus de 125 % ; stable.</p><p><b>{meta.prule.rule}</b><br />{meta.prule.rule_text}</p></section>
      </div><div>
        <section><h2>Modèles et performance</h2>
          <table className="tbl"><thead><tr><th>Modèle</th><th>Résultat</th></tr></thead><tbody>
            <tr><td>Churn de novembre, mobile<small>LightGBM, historique BSS</small></td><td>AUC {num(c.mobile.auc, 3)}, PR-AUC {num(c.mobile.pr_auc, 3)}<small>{c.mobile.test}</small></td></tr>
            <tr><td>Churn de novembre, Maxbox<small>LightGBM, historique BSS</small></td><td>AUC {num(c.maxbox.auc, 3)}, PR-AUC {num(c.maxbox.pr_auc, 3)}<small>{c.maxbox.test}</small></td></tr>
            <tr><td>Churn d'octobre, T1<small>modèle soumis, clients du test T1</small></td><td>PR-AUC publique {num(M.t1.public_pr_auc, 4)}, validation {num(M.t1.validation_pr_auc, 4)}<small>{M.t1.note}</small></td></tr>
            <tr><td>Typologie des contacts, T2<small>contacts sans motif dans le CRM</small></td><td>F1 pondéré public {num(M.t2.public_f1, 4)}<small>{M.t2.note} ; {M.t2.data}</small></td></tr>
            <tr><td>Motif du prochain contact<small>règle, pas un modèle</small></td><td>Bonne famille {pct(100 * n.famille, 0)}, bon code {pct(100 * n.exact, 0)}<small>référence : {pct(100 * n.base_famille, 0)} et {pct(100 * n.base_exact, 0)}</small></td></tr>
            <tr><td>Score réseau à 4 semaines<small>{f.qos.methode}</small></td><td>Erreur {num(f.qos.mae, 2)} point</td></tr>
            {f.site?.auc && <tr><td>Site sous 90 la semaine suivante<small>LightGBM, site et semaine</small></td><td>AUC {num(f.site.auc, 3)}, Brier {num(f.site.brier, 4)}<small>référence naïve : {num(f.site.brier_naif, 4)}</small></td></tr>}
          </tbody></table></section>
        <section><h2>Le modèle de churn est-il bien calibré ?</h2><p>Clients rangés en dix groupes, du moins au plus risqué. Prédit fin septembre, observé en octobre.</p>
          {(["mobile", "maxbox"] as const).map((p) => <Line key={p} label={`Calibration ${p}`} height={150} unit="%" x={c[p].deciles.map((d) => `${p === "mobile" ? "Mobile" : "Maxbox"}, groupe ${d.d}`)} ticks={[{ i: 0, label: p === "mobile" ? "Mobile, moins risqué" : "Maxbox, moins risqué" }, { i: 9, label: "plus risqué" }].map((t) => ({ ...t, i: t.i === 0 ? 1.4 : 8.6 }))} series={[{ name: "Prédit", color: "#d95f00", values: c[p].deciles.map((d) => 100 * d.pred) }, { name: "Observé", color: "#000", values: c[p].deciles.map((d) => 100 * d.obs) }]} />)}</section>
        <section><h2>Qualité des données</h2><table className="tbl"><tbody>{Q.map(([a, b, d]) => <tr key={a}><td>{a}</td><td><b>{b}</b><small>{d}</small></td></tr>)}</tbody></table></section>
        <section><h2>Qui a quel score</h2><p>Les trois épreuves ne couvrent pas les mêmes clients : {num(q.recouvrement["T3 (QoE)"])} ont un score T3, {num(q.recouvrement["T1 test (churn octobre)"])} un risque T1, et {num(q.recouvrement["T3 et T1"])} les deux. La fiche client montre ce qui existe et nomme ce qui manque.</p></section>
        <section><h2>Limites et crédits</h2><p>Le score QoE explique le churn plus qu'il ne l'anticipe : il utilise novembre, le mois à expliquer. La data mobile commence le 22 novembre, la Maxbox le 1er décembre. Les associations affichées ne prouvent pas une cause.</p>
          <p>Limites administratives : geoBoundaries gbOpen (OpenStreetMap, licence ODbL). Noms français des délégations : HDX COD-AB Tunisie (CC BY-IGO). Police Archivo (OFL). L'assistant utilise Amazon Bedrock dans notre compte. Le fond de carte de la page Carte 3D vient d'OpenFreeMap : seules les coordonnées de la zone affichée sont demandées, aucune donnée client. Il est coupé par défaut sur les données réelles.</p></section>
      </div></div>
    </main>);
}
