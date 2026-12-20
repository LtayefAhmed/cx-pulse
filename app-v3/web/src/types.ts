export type LayerId = "qoe" | "qos" | "churn" | "rec" | "tech";
export type Level = "national" | "gov" | "deleg" | "site";
export const SCREENS = ["carte", "carte3d", "apercus", "executif", "risque", "diagnostic", "segments", "clients", "priorites", "agents", "methode", "modele"] as const;
export type Screen = (typeof SCREENS)[number];
export interface LayerInfo { id: LayerId; label: string; title: string; unit: string; stops: number[]; periods: number[]; mesure: string; source: string; filters: boolean; n: string; hit: string }
export interface ZoneRow {
  id: string; name: string; n: number; hit: number; v: number | null; mean: number | null; low: boolean;
  lat?: number; lon?: number; deleg?: string; gov?: string; technos?: string; qos?: number | null; cause?: string; rec?: number | null;
}
export interface MapData { layer: LayerInfo; m: number; available: boolean; reason?: string; level?: string; parent?: string | null; zones: ZoneRow[]; total: { n: number; hit: number; v: number | null; mean: number | null } | null; filters_ignored?: boolean }
export interface Kpi { tech: string; kpi: string; family: string; label: string; unit: string; dir: string; good: number; bad: number }
export interface Card { auc: number; pr_auc: number; base_rate: number; pred_rate: number; n_test: number; test: string; deciles: { d: number; pred: number; obs: number }[] }
export interface Rec { pred_nov: number; obs_nov: number; par_ligne: { pred: Record<string, number>; obs: Record<string, number> }; mae: number; mae_autre: number; methode: string; autre: string; test: string }
export interface Meta {
  mode: "reel" | "fictif"; tiles?: boolean; built_at: string; layers: LayerInfo[]; offers: { product: string; offer: string; n: number }[]; segments: string[]; values: string[]; niveaux: Record<string, number>; seuil_qos: number;
  actions: Record<string, string>; causes: Record<string, string>; familles: { id: string; label: string; poids: number }[]; kpis: Kpi[]; quality: { clients: Record<string, any>; sites: Record<string, any> };
  churn_cards: Record<string, Card>; next_reason: { n: number; exact: number; famille: number; base_exact: number; base_famille: number }; months: string[]; models: { t3: any; t1: any; t2: any }; prule: { rule: string; rule_text: string };
  forecast: { qos: { mae: number; mae_naif: number; n_test: number; methode?: string }; rec: Record<string, Rec>; churn: { pred: number; obs: number; n: number }; site: null | Record<string, any> };
}
export interface CustomerRow {
  msisdn: string; product: string; offer: string; segment: string; value_band: string; tenure: number; gov: string | null; deleg: string | null; site_code: string | null; gov_name: string | null; deleg_name: string | null;
  qoe: number | null; qoe_state: string; churn_nov: number | null; churn_pct: number | null; t1_score: number | null; t1_pct: number | null; priority: number | null; g_qoe: number | null; alerte: boolean | null; action: string; action_label: string | null; pourquoi: string | null;
  n_contacts_3m: number; next_label: string | null; s_global: number | null;
}
