export interface Health { status: string; auth_required?: boolean; authenticated?: boolean; auth_configured?: boolean; version: string; search_configured: boolean; public_sources?: string[]; llm_configured: boolean; ocr_available: boolean; retain_files: boolean; max_upload_mb: number; llm_model: string; mode: "demo" | "real" }
export interface InvestigationSummary { id: number; title: string; status: string; mode: string; created_at: string }
export interface InvestigationDetail { id: number; title: string; status: string; mode: string; messages: { role: string; content: string }[] }
export interface Source { url: string; domain: string; title: string; snippet: string; retrieved_at: string; published_at: string | null; fetch_status: string; excerpt: string }
export interface TimelineEvent { title: string; description: string; date: string | null; precision: string; status: string; source_id: number | null; source_url: string | null }
export interface ProfileField { key: string; value: string; status: string; source_id: number | null; source_url: string | null }
export type ThemePref = "auto" | "light" | "dark";
export interface RunStatus {
  status: string; stage: string; queries_total: number; queries_done: number; sources: number; error: string; note: string;
  runs: { query: string; ok: boolean; error: string }[];
}
export interface UploadedFile {
  id: number; name: string; kind: string; size: number; doc_type: string; method: string; note: string; text: string; retained: boolean;
}
export interface AuditRow { id: number; action: string; investigation_id: number | null; detail: string; created_at: string }
export interface AppSettingItem {
  key: string; label: string; type: "int" | "float" | "bool" | "str"; value: number | boolean | string; default: number | boolean | string;
  source: "override" | "env" | "default"; min: number | null; max: number | null;
}
