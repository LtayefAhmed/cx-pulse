import { AlertTriangle, Check, RotateCw, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { exportCsv, post } from "../api";
import { useStore } from "../store";

export const Skeleton = ({ lines = 5, h = 18 }: { lines?: number; h?: number }) => <div className="skel" aria-label="Chargement" role="status">{Array.from({ length: lines }, (_, i) => <i key={i} style={{ height: h, width: `${96 - ((i * 17) % 40)}%` }} />)}</div>;
export const Failure = ({ msg, retry }: { msg: string; retry?: () => void }) => <div className="failure" role="alert"><AlertTriangle size={18} aria-hidden /><p>{msg}</p>{retry && <button className="btn" onClick={retry}><RotateCw size={15} aria-hidden />Réessayer</button>}</div>;
export const Empty = ({ children }: { children: ReactNode }) => <p className="empty">{children}</p>;
export function Seg<T extends string>({ value, options, onChange, label }: { value: T; options: { id: T; label: string; disabled?: boolean }[]; onChange: (v: T) => void; label: string }) {
  return <div className="seg" role="group" aria-label={label}>{options.map((o) => <button key={o.id} aria-pressed={value === o.id} disabled={o.disabled} onClick={() => onChange(o.id)}>{o.label}</button>)}</div>;
}

export function DialogHost() {
  const { dialog, set } = useStore();
  const ref = useRef<HTMLDialogElement>(null), [busy, setBusy] = useState(false), [err, setErr] = useState("");
  useEffect(() => { const d = ref.current; if (!d) return; setErr(""); if (dialog && !d.open) d.showModal(); if (!dialog && d.open) d.close(); }, [dialog]);
  return (
    <dialog ref={ref} className="dialog" onClose={() => set({ dialog: null })} aria-labelledby="dlg-t">
      {dialog && <>
        <h2 id="dlg-t">{dialog.title}</h2><p>{dialog.body}</p>{err && <p className="err" role="alert">{err}</p>}
        <div className="row end"><button className="btn" onClick={() => set({ dialog: null })}><X size={16} aria-hidden />Annuler</button>
          <button className="btn pri" autoFocus disabled={busy} onClick={async () => { setBusy(true); try { const t = await dialog.run(); set({ dialog: null, toast: t || "Fait" }); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } }}><Check size={16} aria-hidden />{busy ? "En cours" : dialog.confirm}</button></div>
      </>}
    </dialog>
  );
}
export function Toast() {
  const { toast, set } = useStore();
  useEffect(() => { if (toast) { const t = setTimeout(() => set({ toast: null }), 4500); return () => clearTimeout(t); } }, [toast]);
  return <div className="toast" role="status" aria-live="polite" data-on={!!toast}>{toast}</div>;
}

const KIND: Record<string, string> = { clients: "clients", sites: "sites", segments: "segments" };
export function askExport(kind: "clients" | "sites" | "segments", filters: Record<string, any>, what: string, n?: number) {
  useStore.getState().set({ dialog: { title: `Exporter ${what} ?`, confirm: "Exporter le CSV", body: `${n !== undefined ? `${n.toLocaleString("fr-FR")} ${KIND[kind]} avec jetons pseudonymisés, scores et action recommandée.` : `Liste des ${KIND[kind]} avec scores et action recommandée.`} Le fichier reste soumis à l'accord de confidentialité : il ne doit pas quitter l'environnement du hackathon.`,
    run: async () => `${(await exportCsv(kind, filters)).toLocaleString("fr-FR")} lignes exportées` } });
}
export function askAction(titre: string, cible: string, type: string, n?: number) {
  useStore.getState().set({ dialog: { title: "Créer cette action ?", confirm: "Créer l'action", body: `${titre}. Cible : ${cible}${n ? `, ${n.toLocaleString("fr-FR")} clients` : ""}. Elle sera ajoutée au plan d'action avec le statut « À valider ».`, run: async () => { await post("/api/actions", { titre, cible, type, n, confirm: true }); return "Action créée, à valider dans la vue exécutive"; } } });
}

/** Note explicative repliée sur une ligne : le détail reste à un clic, sans charger l'écran. */
export function Hint({ children, className = "" }: { children: ReactNode; className?: string }) {
  const ref = useRef<HTMLParagraphElement>(null), [open, setOpen] = useState(false), [long, setLong] = useState(false);
  useEffect(() => { const el = ref.current; if (!el) return; const m = () => setLong(el.scrollHeight > el.clientHeight + 2 || open); m(); const ro = new ResizeObserver(m); ro.observe(el); return () => ro.disconnect(); }, [open]);
  return <div className={`hint-w ${className}`}><p ref={ref} className="hint" data-open={open || undefined}>{children}</p>{long && <button className="lnk more" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Réduire" : "Lire la suite"}</button>}</div>;
}
