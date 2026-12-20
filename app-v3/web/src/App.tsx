import { Bookmark, Trash2 } from "lucide-react";
import { Component, lazy, Suspense, useEffect, useState, type ComponentType, type ReactNode } from "react";
import Agent, { AgentRoom } from "./agent/Agent";
import { get } from "./api";
import MapScreen from "./map/MapScreen";
import { openHash, toHash, useStore } from "./store";
import type { Meta } from "./types";
import { DialogHost, Failure, Skeleton, Toast } from "./ui/bits";
import { FilterBar, SubNav, Top } from "./ui/Top";

// Carte 3D (MapLibre et deck.gl) : chargée seulement à l'ouverture, et seulement si elle est présente dans ce dépôt
const G3 = Object.values(import.meta.glob<{ default: ComponentType }>("./geo3d/index.tsx"))[0];
const Geo3D = G3 ? lazy(G3) : null;
const an = () => import("./screens/Analyse"), pickA = (k: "Insights" | "Risk" | "Diagnostic" | "Segments" | "Model") => lazy(() => an().then((m) => ({ default: m[k] })));
const Insights = pickA("Insights"), Risk = pickA("Risk"), Diagnostic = pickA("Diagnostic"), Segments = pickA("Segments"), Model = pickA("Model");

/** Une carte 3D en panne ne doit pas emporter l'application : on renvoie vers la carte en relief. */
class Safe extends Component<{ children: ReactNode }, { bad: boolean }> {
  state = { bad: false };
  static getDerivedStateFromError() { return { bad: true }; }
  render() { return this.state.bad ? <NoGeo /> : this.props.children; }
}
const NoGeo = () => <main className="page"><h1>Carte 3D indisponible</h1><p className="empty">Cette vue n'a pas pu se charger sur cet appareil. La carte en relief montre les mêmes chiffres.</p><button className="btn pri" onClick={() => useStore.getState().set({ screen: "carte" })}>Ouvrir la carte</button></main>;
const Executive = lazy(() => import("./screens/Executive")), Priorities = lazy(() => import("./screens/Priorities")), Clients = lazy(() => import("./screens/Clients")), Method = lazy(() => import("./screens/Method"));

/** Vues enregistrées : seul l'état de l'écran (zone, couche, filtres) est gardé dans ce navigateur, aucune donnée. */
function Views() {
  const [v, setV] = useState<{ n: string; h: string }[]>(() => { try { return JSON.parse(localStorage.getItem("cxp-vues") || "[]"); } catch { return []; } }), [open, setOpen] = useState(false), [n, setN] = useState("");
  const save = (x: typeof v) => { setV(x); try { localStorage.setItem("cxp-vues", JSON.stringify(x)); } catch { /* stockage indisponible */ } };
  return (
    <div className="views"><button className="btn ghost" aria-expanded={open} onClick={() => setOpen(!open)}><Bookmark size={15} aria-hidden />Vues</button>
      {open && <div className="views-p"><form onSubmit={(e) => { e.preventDefault(); const s = useStore.getState(); save([{ n: n.trim() || `Vue ${v.length + 1}`, h: toHash(s) }, ...v].slice(0, 12)); setN(""); }}><input className="inp" aria-label="Nom de la vue" placeholder="Nommer la vue actuelle" value={n} onChange={(e) => setN(e.target.value)} /><button className="btn pri">Enregistrer</button></form>
        {v.length === 0 ? <p className="empty small">Enregistrer la zone, la couche et les filtres en cours pour y revenir d'un clic.</p> : <ul>{v.map((x, i) => <li key={i}><button className="lnk" onClick={() => { openHash(x.h); setOpen(false); }}>{x.n}</button><button className="icon" aria-label={`Supprimer ${x.n}`} onClick={() => save(v.filter((_, k) => k !== i))}><Trash2 size={15} /></button></li>)}</ul>}</div>}</div>);
}

export default function App() {
  const { meta, screen, set, agent } = useStore(), [err, setErr] = useState("");
  const load = () => { setErr(""); get<Meta>("/api/meta").then((m) => set({ meta: m }), (e) => setErr(e.message)); };
  useEffect(load, []);
  useEffect(() => { document.querySelector("main.page")?.scrollTo(0, 0); window.scrollTo(0, 0); }, [screen]);
  return (
    <div className="app" data-screen={screen} data-agent={agent || undefined}>
      <a className="skip" href="#contenu">Aller au contenu</a>
      <Top />
      {meta && <div className="bar" data-one={["agents"].includes(screen) || undefined}><SubNav /><FilterBar />{!["methode", "modele", "agents"].includes(screen) && <Views />}</div>}
      <div className="body" id="contenu">
        {err ? <main className="page"><Failure msg={err} retry={load} /></main> : !meta ? <div className="boot"><span className="beat" />Connexion aux données</div> :
          <Suspense fallback={<main className="page"><Skeleton lines={12} h={26} /></main>}>{screen === "carte" ? <MapScreen /> : screen === "executif" ? <Executive /> : screen === "priorites" ? <Priorities /> : screen === "clients" ? <Clients /> : screen === "apercus" ? <Insights /> : screen === "risque" ? <Risk /> : screen === "diagnostic" ? <Diagnostic /> : screen === "segments" ? <Segments /> : screen === "modele" ? <Model /> : screen === "agents" ? <AgentRoom /> : screen === "carte3d" ? <Safe>{Geo3D ? <Geo3D /> : <NoGeo />}</Safe> : <Method />}</Suspense>}
      </div>
      <Agent />
      <DialogHost /><Toast />
    </div>);
}
