import { randomUUID } from "node:crypto";

export type Stage = "received" | "deduplication" | "download" | "ocr" | "clinic_photo" | "drug_photo" | "clinic_lookup" | "kurinikku" | "clinic_model" | "drug_match" | "drug_model" | "drug_info" | "reply" | "total";
export type Outcome = "ok" | "error" | "empty" | "retry" | "partial" | "unavailable" | "duplicate" | "help";
export type Event = { id: string; at: string; stage: Stage; outcome: Outcome; ms: number };
export type Reporter = (event: Event) => void;

export class Trace {
  private readonly id = randomUUID();

  constructor(private readonly report?: Reporter) {}

  mark(stage: Stage, outcome: Outcome, startedAt = performance.now()) {
    this.report?.({ id: this.id, at: new Date().toISOString(), stage, outcome, ms: Math.round(performance.now() - startedAt) });
  }

  async step<T>(stage: Stage, run: () => Promise<T>, classify: (result: T) => Outcome = () => "ok"): Promise<T> {
    const start = performance.now();
    try {
      const result = await run();
      this.mark(stage, classify(result), start);
      return result;
    } catch (error) {
      this.mark(stage, "error", start);
      throw error;
    }
  }
}
