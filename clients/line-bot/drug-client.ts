/** kusuri-drug API 호출. 응답 타입은 이 봇에서 쓰는 필드만 적었다 (전체는 docs/similar.md, docs/rag.md). */

export interface Ingredient {
  code: string;
  ja: string;
  ko: string;
  en: string;
}

export interface KrDrug {
  item_seq: string;
  name: string;
  company?: string;
  form?: string | null;
  form_match: boolean | null;
  tier: "same" | "main";
  matched: Ingredient[];
  missing: Ingredient[];
  extra: Ingredient[];
  extra_unknown: string[];
  caveat_ja?: string;
  amounts?: Record<string, string> | null;
  per?: string | null;
  same_composition: { count: number; names: string[] };
}

export interface SameClassDrug {
  item_seq: string;
  name: string;
  kr_ingredients: Ingredient[];
}

export interface JpDrug {
  name?: string | null;
  ingredients_scope: "full" | "selfmed_only" | "input" | "none";
  ingredients?: (Ingredient & { amount?: string | null })[];
  basis?: string | null;
  carry_candidates?: string[];
}

export interface Bilingual {
  ja: string;
  ko: string;
}

export type SimilarResponse =
  | { status: "ambiguous"; candidates: string[]; total: number; message: Bilingual }
  | { status: "not_found"; message: Bilingual }
  | {
      status: "ok" | "no_ingredients" | "unsupported_crude";
      jp?: JpDrug;
      kr_similar: KrDrug[];
      kr_same_class: SameClassDrug[];
      kr_rx_same?: { name: string }[];
      notes_ja?: string[];
    };

export interface PrescriptionDrug {
  input: string;
  status: "found" | "ambiguous" | "not_found" | string;
  name?: string;
  ingredients?: Ingredient[];
  unrecognized_ingredients?: string[];
  candidates?: string[];
}

export type OverlapStatus = "duplicate" | "same_class" | "no_overlap_found" | "cannot_confirm" | "not_checked";

export type PrescriptionResponse =
  | { status: "no_drugs"; message: Bilingual }
  | {
      status: "ok";
      drugs: PrescriptionDrug[];
      my_jp: PrescriptionDrug[];
      overlap: {
        status: OverlapStatus;
        complete: boolean;
        duplicates: { ingredient: Ingredient; kr_drug: string; jp_drug: string }[];
        same_class: { kr_drug: string; kr_ingredient: Ingredient; jp_drug: string; jp_ingredient: Ingredient }[];
      };
      notes_ja: string[];
    };

export type AskResponse =
  | { status: "no_document"; message: Bilingual }
  | {
      status: "ok";
      product: { item_seq: string; name: string; url: string };
      answer: string | null;
      answer_status: "ok" | "no_api_key" | "failed";
      sources: { n: number; section: string; title: string; text: string }[];
    };

export interface SimilarInput {
  jan?: string;
  name?: string;
  ingredients?: string[];
  form?: string;
}

export interface PrescriptionInput {
  drugs?: string[];
  text?: string;
  my_jp?: string[];
  my_jp_ingredients?: string[];
}

export interface AskInput {
  question: string;
  item_seq?: string;
  name?: string;
}

/** 서버에 연결할 수 없거나, 시간 초과이거나, 2xx가 아닌 응답. */
export class DrugApiError extends Error {
  constructor(
    message: string,
    readonly status?: number,
  ) {
    super(message);
    this.name = "DrugApiError";
  }
}

export interface DrugClientOptions {
  /** 기본값: KUSURI_DRUG_URL 환경 변수, 없으면 http://127.0.0.1:8100 */
  baseUrl?: string;
  /** 설명서 질문은 몇 초 걸린다. */
  timeoutMs?: number;
  fetch?: typeof fetch;
}

export function createDrugClient(options: DrugClientOptions = {}) {
  const baseUrl = (options.baseUrl ?? process.env.KUSURI_DRUG_URL ?? "http://127.0.0.1:8100").replace(/\/+$/, "");
  const timeoutMs = options.timeoutMs ?? 20_000;
  const doFetch = options.fetch ?? fetch;

  async function post<T>(path: string, body: unknown): Promise<T> {
    let response: Response;
    try {
      response = await doFetch(baseUrl + path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(timeoutMs),
      });
    } catch (error) {
      throw new DrugApiError(`${path}: ${error instanceof Error ? error.message : String(error)}`);
    }
    if (!response.ok) throw new DrugApiError(`${path}: HTTP ${response.status}`, response.status);
    return (await response.json()) as T;
  }

  return {
    similar: (input: SimilarInput) => post<SimilarResponse>("/v1/drug/similar", input),
    prescription: (input: PrescriptionInput) => post<PrescriptionResponse>("/v1/drug/prescription", input),
    ask: (input: AskInput) => post<AskResponse>("/v1/drug/ask", input),
  };
}

export type DrugClient = ReturnType<typeof createDrugClient>;
