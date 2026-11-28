import "server-only";

import type { Clinic, MatchingLookup } from "./agent";

// Opening records bundled with chikumyeon-matching v1.2.0.
const CLINIC_RECORD_DATE = "2025-12-31";

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" ? value as Record<string, unknown> : {};
}

function field(value: unknown, maxLength: number) {
  const text = typeof value === "string" ? value.trim() : "";
  return text.length <= maxLength && !/[\r\n]/.test(text) ? text : "";
}

function clinic(value: unknown): Clinic | null {
  const row = record(value);
  const name = field(row.name, 100);
  const address = field(row.address, 300);
  const identifier = field(row.ykiho, 256);
  if (!name || !address || !/^[A-Za-z0-9+/=]+$/.test(identifier)) return null;
  const url = new URL("https://www.hira.or.kr/ra/hosp/hospInfoAjax.do");
  url.searchParams.set("isNewWindow", "Y");
  url.searchParams.set("ykiho", identifier);
  return { name, address, aliases: [], opening: { url: url.href, checkedAt: CLINIC_RECORD_DATE } };
}

function drug(value: unknown) {
  const row = record(value);
  const name = field(row.name, 160);
  const item_seq = field(row.item_seq, 9);
  return name && /^\d{9}$/.test(item_seq) ? { name, item_seq } : null;
}

export function chikumyeonLookup(value: string | undefined): MatchingLookup | null {
  if (!value) return null;
  const url = URL.parse(value);
  if (!url || url.protocol !== "http:" || url.hostname !== "127.0.0.1"
      || url.username || url.password || url.pathname !== "/" || url.search || url.hash) {
    throw new Error("ANSIM_MATCHING_URL must be a local HTTP origin on 127.0.0.1");
  }

  const post = async (path: string, body: object) => {
    const response = await fetch(new URL(path, url), {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
      redirect: "error",
      cache: "no-store",
      signal: AbortSignal.timeout(3_000),
    });
    if (!response.ok) throw new Error("Matching lookup failed");
    return record(await response.json());
  };

  return {
    async clinic(text) {
      if (text.length > 2000) return { candidates: [], confirmed: null };
      const result = await post("/clinic", { text, top_k: 4 });
      const blocked = record(result.blocked);
      const status = result.card_code;
      if (blocked.out_of_scope === true || (status !== "confirm" && status !== "brand_confirm" && status !== "candidates")) {
        return { candidates: [], confirmed: null };
      }
      const rows = status === "brand_confirm" ? result.branches : result.candidates;
      const confirmed = status === "confirm" && blocked.out_of_scope === false
        && blocked.branch_unclear === false && blocked.short_acronym === false ? clinic(result.top1) : null;
      const candidates = (Array.isArray(rows) ? rows : []).slice(0, 4).map(clinic).filter((row) => row !== null);
      return { candidates: candidates.length ? candidates : confirmed ? [confirmed] : [], confirmed };
    },
    async drug(name) {
      if (name.length > 160) return null;
      const result = await post("/drug", { front: name, top_k: 3 });
      if (result.card_code !== "confirm" && result.card_code !== "candidates") return null;
      const candidate_items = (Array.isArray(result.candidates) ? result.candidates : []).slice(0, 3).map(drug).filter((row) => row !== null);
      const top = result.card_code === "confirm" && result.source === "model" ? drug(result.top1) : null;
      return top
        ? { input: name, status: "found", matched_by: "product_name", ...top, candidate_items }
        : { input: name, status: "candidates", candidate_items };
    },
  };
}
