/** kusuri-drug API 호출. 응답 타입은 이 봇에서 쓰는 필드만 적었다 (전체는 docs/api.md). */

export interface Ingredient {
  code: string;
  ja: string;
  ko: string;
  en: string;
}

export interface Bilingual {
  ja: string;
  ko: string;
}

export interface Candidate {
  item_seq: string;
  name: string;
  company?: string | null;
}

export interface PrescriptionDrug {
  input: string;
  status: "found" | "ambiguous" | "not_found" | string;
  name?: string;
  ingredients?: Ingredient[];
  unrecognized_ingredients?: string[];
  candidates?: string[];
  /** 품목이 하나로 정해지면 item_seq, 아니면 candidate_items에서 고른다. */
  item_seq?: string | null;
  candidate_items?: Candidate[];
}

export type PrescriptionResponse =
  | { status: "no_drugs"; message: Bilingual }
  | { status: "ok"; drugs: PrescriptionDrug[]; notes_ja: string[] };

export type PhotoResponse =
  | { status: "no_drugs" | "read_failed"; message: Bilingual }
  | { status: "ok"; read: { name: string; strength: string | null }[]; drugs: PrescriptionDrug[]; notes_ja: string[] };

export type AskResponse =
  | { status: "no_document"; message: Bilingual }
  | {
      status: "ok";
      product: { item_seq: string; name: string; url: string };
      answer: string | null;
      answer_status: "ok" | "no_api_key" | "failed";
      sources: { n: number; section: string; title: string; text: string }[];
    };

export type CautionKind = "warning" | "do_not" | "consult" | "pregnancy";

export interface Caution {
  kind: CautionKind;
  title: string;
  items: string[];
}

export interface InfoProduct {
  item_seq: string;
  name: string;
  company?: string | null;
  url: string;
}

export type InfoResponse =
  | { status: "ambiguous"; candidates: Candidate[]; total: number; message: Bilingual }
  | { status: "no_product"; ingredients: Ingredient[]; message: Bilingual }
  | { status: "not_found"; message: Bilingual }
  | {
      status: "no_document";
      product: InfoProduct;
      ingredients: Ingredient[];
      unrecognized_ingredients: string[];
      message: Bilingual;
    }
  | {
      status: "ok";
      product: InfoProduct;
      ingredients: Ingredient[];
      unrecognized_ingredients: string[];
      amounts?: Record<string, string> | null;
      /** 분량의 기준. per는 한국어 원문, per_ja는 "100mL" 같은 일본어 표기(만들 수 없으면 null). */
      per?: string | null;
      per_ja?: string | null;
      translation: "ok" | "no_api_key" | "failed";
      /** 번역하지 못하면 null. 그때는 source(한국어 원문)를 쓴다. */
      efficacy: string[] | null;
      cautions: Caution[] | null;
      source: { efficacy: string[]; cautions: Caution[] };
      omitted: string[];
      notes_ja: string[];
    };

export interface InfoInput {
  item_seq?: string;
  name?: string;
}

export interface PrescriptionInput {
  drugs?: string[];
  text?: string;
}

export interface PhotoInput {
  /** 사진 파일의 base64 (JPEG, PNG, WEBP, 10MB 이하) */
  image: string;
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
  /** 기본값 60초. 처음 보는 약은 설명서를 받아 번역하느라 20초 안팎이 걸린다. */
  timeoutMs?: number;
  fetch?: typeof fetch;
}

export function createDrugClient(options: DrugClientOptions = {}) {
  const baseUrl = (options.baseUrl ?? process.env.KUSURI_DRUG_URL ?? "http://127.0.0.1:8100").replace(/\/+$/, "");
  const timeoutMs = options.timeoutMs ?? 60_000;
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
    info: (input: InfoInput) => post<InfoResponse>("/v1/drug/info", input),
    prescription: (input: PrescriptionInput) => post<PrescriptionResponse>("/v1/drug/prescription", input),
    /** 응답은 prescription과 같은 모양이라 prescriptionMessage에 그대로 넘길 수 있다. */
    photo: (input: PhotoInput) => post<PhotoResponse>("/v1/drug/photo", input),
    ask: (input: AskInput) => post<AskResponse>("/v1/drug/ask", input),
  };
}

export type DrugClient = ReturnType<typeof createDrugClient>;
