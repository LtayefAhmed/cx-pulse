import { ArrowUp, Check, Database, Maximize2, ShieldCheck, TriangleAlert, X } from "lucide-react";
import { Fragment, useEffect, useRef, useState } from "react";
import { create } from "zustand";
import { tok } from "../fmt";
import { openHash, useStore } from "../store";
import { askAction, askExport } from "../ui/bits";

interface Source { tool: string; label: string; period: string; hash?: string }
interface Act { type: string; label: string; detail: string; params: any }
export interface Step { outil: string; role: string; args: Record<string, any>; source: string | null; etat: string; ms?: number }
interface Msg { role: "user" | "assistant"; text: string; sources?: Source[]; actions?: Act[]; verified?: boolean; refused?: boolean; error?: boolean; steps?: Step[] }

const ASK = ["Pourquoi le réseau de Kasserine est-il dégradé ?", "Quels sont les 5 clients à appeler en premier ?", "Compare Sfax et Sousse", "Exporte les clients à forte valeur à risque à Sfax"];
const ASK2 = [...ASK, "Quel gouvernorat a le plus fort risque de churn ?", "Quels segments de clients faut-il cibler en premier ?", "Quels sites faut-il réparer en premier à Nabeul ?", "Quel est le nom du client le plus à risque ?"];

/** Conversation partagée entre le panneau et la salle des agents. */
export const useChat = create<{ msgs: Msg[]; busy: boolean; steps: Step[]; phase: "repos" | "orchestre" | "synthese" | "fini"; done: Record<string, string>; send: (q: string) => void; mark: (k: string, v: string) => void; clear: () => void }>((set, get) => ({
  msgs: [], busy: false, steps: [], phase: "repos", done: {}, mark: (k, v) => set({ done: { ...get().done, [k]: v } }), clear: () => set({ msgs: [], steps: [], phase: "repos", done: {} }),
  send: async (q) => {
    if (!q.trim() || get().busy) return;
    const m: Msg[] = [...get().msgs, { role: "user", text: q.trim() }], st = useStore.getState();
    set({ msgs: m, busy: true, steps: [], phase: "orchestre" });
    const end = (x: Msg) => set({ msgs: [...m, { ...x, steps: get().steps }], busy: false, phase: "fini" });
    try {
      const r = await fetch("/api/agent/stream", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ messages: m.filter((x) => !x.error).slice(-8).map((x) => ({ role: x.role, text: x.text })), context: { screen: st.screen, zone: st.zone, client: st.client, layer: st.layer, m: st.m, filters: st.filters } }) });
      if (!r.ok || !r.body) throw new Error(`Le serveur a répondu ${r.status}.`);
      const rd = r.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "", ok = false;
      for (;;) {
        const { value, done } = await rd.read();
        if (done) break;
        buf += value;
        const ls = buf.split("\n"); buf = ls.pop()!;
        for (const l of ls) {
          if (!l) continue;
          const e = JSON.parse(l);
          if (e.type === "outil") { const s = get().steps.slice(); s[e.i] = e.etape; set({ steps: s, phase: "orchestre" }); }
          else if (e.type === "synthese") set({ phase: "synthese" });
          else if (e.type === "erreur") { ok = true; end({ role: "assistant", text: e.message, error: true }); }
          else if (e.type === "reponse") { ok = true; end({ role: "assistant", text: e.data.text, sources: e.data.sources, actions: e.data.actions, verified: e.data.verified, refused: e.data.refused }); }
        }
      }
      if (!ok) throw new Error("La réponse s'est interrompue. Reposer la question.");
    } catch (e: any) { end({ role: "assistant", text: e instanceof TypeError ? "Le serveur CX PULSE ne répond pas." : e.message, error: true }); }
  },
}));

/** Texte de l'assistant : gras, listes, et jetons client ou codes de site cliquables. */
function Rich({ t }: { t: string }) {
  const { openClient, go } = useStore.getState();
  const ids = (s: string) => s.split(/(\bMSI_\w+|\bZ\d{2}_\w+|\bDEMO\d{4}\b)/).map((x, i) => (i % 2 ? <button key={i} className="lnk" title={x} onClick={() => (x.startsWith("MSI_") ? openClient(x) : go("site", x))}>{tok(x)}</button> : <Fragment key={i}>{x}</Fragment>));
  return <>{t.split("\n").filter((l) => l.trim()).map((l, i) => <p key={i} className={/^\s*[-*•]\s/.test(l) ? "li" : /^\s*\d+[.)]\s/.test(l) ? "ln" : ""}>{l.replace(/^\s*[-*•]\s/, "").split(/(\*\*[^*]+\*\*)/).map((s, k) => s.startsWith("**") ? <b key={k}>{ids(s.slice(2, -2))}</b> : <Fragment key={k}>{ids(s.replace(/^#+\s*/, ""))}</Fragment>)}</p>)}</>;
}

function Chat({ prompts, focus }: { prompts: string[]; focus: boolean }) {
  const s = useStore(), { set } = s, { msgs, busy, done, send, mark } = useChat();
  const [t, setT] = useState(""), end = useRef<HTMLDivElement>(null), inp = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (focus) setTimeout(() => inp.current?.focus({ preventScroll: true }), 60); }, [focus]);
  useEffect(() => { const b = end.current?.parentElement; b?.scrollTo({ top: b.scrollHeight }); }, [msgs, busy]);
  const go = (q: string) => { if (!busy) { send(q); setT(""); } };
  const run = (key: string, a: Act) => {
    const p = a.params || {};
    if (a.type === "open_zone") { s.go(p.level, p.id); if (p.layer) set({ layer: p.layer }); }
    else if (a.type === "open_client") s.openClient(p.msisdn);
    else if (a.type === "filter_map") set({ screen: "carte", ...(p.layer ? { layer: p.layer } : {}), ...(p.m ? { m: p.m } : {}), filters: { product: "", offer: "", segment: "", value: "", ...p.filters }, ...(p.zone ? { zone: p.zone } : {}) });
    else if (a.type === "compare") set({ screen: "carte", zone: p.a, compare: `${p.b.level}:${p.b.id}` });
    else if (a.type === "export") { askExport(p.kind, p.filters, p.what ?? "cette population", p.n); return; }
    else if (a.type === "create_action") { askAction(p.titre, p.cible, "assistant", p.n); return; }
    mark(key, "ok");
  };
  return <>
    <div className="agent-m" role="log" aria-live="polite">
      {msgs.length === 0 && <div className="agent-0"><p>Posez une question sur une zone, un site ou un client. Les réponses n'utilisent que les chiffres calculés par l'application, avec leur source. Toute action attend votre confirmation.</p>{prompts.map((q) => <button key={q} onClick={() => go(q)}>{q}</button>)}</div>}
      {msgs.map((m, i) => <div key={i} className={`msg ${m.role}${m.error ? " err" : ""}`}><Rich t={m.text} />
        {m.actions && m.actions.length > 0 && <div className="prop">{m.actions.map((a, k) => { const key = `${i}.${k}`; return <div key={key}><div><b>{a.label}</b><span>{a.detail}</span></div>{done[key] ? <em>{done[key] === "ok" ? <><Check size={14} aria-hidden />Fait</> : "Ignorée"}</em> : <span className="row"><button className="btn pri" onClick={() => run(key, a)}>Confirmer</button><button className="btn" onClick={() => mark(key, "no")}>Ignorer</button></span>}</div>; })}</div>}
        {m.role === "assistant" && !m.error && (m.sources?.length || m.refused) ? <div className="srcs">{m.sources?.map((x, k) => <button key={k} title={x.period} disabled={!x.hash} onClick={() => x.hash && openHash(x.hash)}><Database size={12} aria-hidden />{x.label}<span>{x.period}</span></button>)}
          {m.verified && m.sources?.length ? <span className="ver"><ShieldCheck size={14} aria-hidden />Chiffres vérifiés dans les sources</span> : m.refused ? <span className="ver no"><TriangleAlert size={14} aria-hidden />Pas de donnée pour répondre</span> : null}</div> : null}</div>)}
      {busy && <div className="msg assistant wait" role="status"><span className="beat" />Lecture des données</div>}
      <div ref={end} />
    </div>
    <form onSubmit={(e) => { e.preventDefault(); go(t); }}><textarea ref={inp} rows={2} value={t} placeholder="Votre question" aria-label="Votre question à l'assistant" onChange={(e) => setT(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); go(t); } if (e.key === "Escape") set({ agent: false }); }} /><button className="send" aria-label="Envoyer" disabled={busy || !t.trim()}><ArrowUp size={19} /></button></form>
  </>;
}

export default function Agent() {
  const { set, agent, screen } = useStore(), open = agent && screen !== "agents";
  return (
    <aside id="agent" className="agent" data-open={open} aria-label="Assistant CX PULSE" inert={!open}>
      <div className="agent-h"><h2>Assistant</h2><span className="row"><button className="icon" aria-label="Ouvrir la salle des agents" title="Ouvrir la salle des agents" onClick={() => set({ screen: "agents", agent: false })}><Maximize2 size={17} /></button><button className="icon" aria-label="Fermer l'assistant" onClick={() => set({ agent: false })}><X size={19} /></button></span></div>
      {open && <Chat prompts={ASK} focus={open} />}
    </aside>);
}

const ROLE: Record<string, [string, string, number]> = { reseau: ["Réseau", "zones, sites, KPI", 70], churn: ["Churn", "risque, segments", 210], diagnostic: ["Diagnostic", "score, comparaison", 350], service: ["Service client", "appels, actions", 490] };
const TOOL: Record<string, string> = { fiche_zone: "Fiche de zone", fiche_client: "Fiche client", comparer_zones: "Comparaison de zones", classer_zones: "Classement de zones", clients_prioritaires: "Clients prioritaires", sites_prioritaires: "Sites prioritaires", segments_prioritaires: "Segments prioritaires", synthese_nationale: "Synthèse nationale", methode: "Méthode", proposer_ouverture: "Proposer une ouverture", proposer_filtre_carte: "Proposer un filtre", proposer_export: "Proposer un export", proposer_action: "Proposer une action", proposer_comparaison: "Proposer une comparaison" };

function Graph({ steps, phase }: { steps: Step[]; phase: string }) {
  const used = new Set(steps.map((s) => s.role)), now = steps.find((s) => s.etat === "en cours")?.role, live = phase === "orchestre" || phase === "synthese";
  const node = (x: number, y: number, t: string, sub: string, on: boolean, hot: boolean, w = 124) => <g key={t} className={`nd${on ? " on" : ""}${hot ? " hot" : ""}`}><rect x={x - w / 2} y={y} width={w} height={46} /><text x={x} y={y + 20} textAnchor="middle" className="a">{t}</text><text x={x} y={y + 36} textAnchor="middle" className="b">{sub}</text></g>;
  return (
    <svg viewBox="0 0 560 286" className="graph" role="img" aria-label={used.size ? `Rôles sollicités : ${[...used].map((r) => ROLE[r][0]).join(", ")}` : "Aucun rôle sollicité pour l'instant"}>
      {Object.entries(ROLE).map(([k, [, , x]]) => <g key={k}><path className={`ed${used.has(k) ? " on" : ""}${now === k ? " hot" : ""}`} d={`M280,56 C280,90 ${x},80 ${x},118`} /><path className={`ed${used.has(k) && phase !== "orchestre" ? " on" : ""}${used.has(k) && phase === "synthese" ? " hot" : ""}`} d={`M${x},164 C${x},200 280,190 280,228`} /></g>)}
      {node(280, 10, "Orchestrateur", "choisit les outils", phase !== "repos", live && !now && phase === "orchestre", 150)}
      {Object.entries(ROLE).map(([k, [t, s, x]]) => node(x, 118, t, s, used.has(k), now === k))}
      {node(280, 228, "Synthèse", "vérifie les chiffres", phase === "fini" || phase === "synthese", phase === "synthese", 150)}
    </svg>);
}

export function AgentRoom() {
  const { ask, set } = useStore(), { steps, phase, msgs, busy, clear, send } = useChat();
  useEffect(() => { if (ask && !busy) { set({ ask: null }); send(ask); } }, [ask]);
  return (
    <main className="page room">
      <section className="room-c"><div className="agent-h"><h2>Conversation</h2>{msgs.length > 0 && <button className="lnk" disabled={busy} onClick={clear}>Nouvelle conversation</button>}</div><Chat prompts={ASK2} focus={innerWidth > 780} /></section>
      <div className="room-r"><h1>Salle des agents</h1><p>Quatre rôles d'un seul assistant (Amazon Nova Lite), pas quatre modèles séparés. Un rôle s'allume quand un de ses outils est réellement appelé.</p>
        <Graph steps={steps} phase={phase} />
        <section><h2>Trace des outils appelés</h2>{steps.length === 0 ? <p className="empty small">{phase === "fini" ? "Aucun outil appelé : la réponse est un refus, décidé avant toute lecture de données." : busy ? "L'orchestrateur choisit un outil." : "Poser une question pour voir les outils s'enchaîner."}</p> :
          <ol className="trace">{steps.map((s, i) => <li key={i} data-live={s.etat === "en cours" || undefined}><b>{TOOL[s.outil] ?? s.outil}</b><span>{ROLE[s.role][0]}</span><p>{Object.entries(s.args).map(([k, v]) => `${k} : ${typeof v === "string" && v.startsWith("MSI_") ? tok(v) : v === true ? "oui" : v}`).join(", ") || "sans paramètre"}</p><p className="hint">{s.etat === "en cours" ? "En cours" : `${s.outil.startsWith("proposer_") && !s.source ? "Proposition en attente de votre confirmation" : s.source ? (s.etat === "fait" ? `Source : ${tokIn(s.source)}` : tokIn(s.source)) : s.etat}${s.ms !== undefined ? `, ${s.ms} ms` : ""}`}</p></li>)}</ol>}</section>
      </div>
    </main>);
}
const tokIn = (s: string) => s.replace(/MSI_\w+/g, tok);
