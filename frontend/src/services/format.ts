/** O backend guarda datas em UTC, mas o SQLite as devolve sem fuso: tratamos como UTC. */
export function parseUtc(iso: string): Date {
  return new Date(/[zZ]|[+-]\d{2}:?\d{2}$/.test(iso) ? iso : iso + "Z");
}
export const fmtDateTime = (iso: string) => parseUtc(iso).toLocaleString("pt-BR");
export const fmtDate = (iso: string) => parseUtc(iso).toLocaleDateString("pt-BR");
