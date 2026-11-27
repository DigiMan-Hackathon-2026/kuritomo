import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { createDrugClient, DrugApiError } from "../drug-client.js";
import { askMessage, errorMessage, parseDrugPostback, prescriptionMessage, similarMessage } from "../drug-messages.js";

const load = (name: string) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const actions = (m: { quickReply?: { items?: unknown[] } }) =>
  (m.quickReply?.items ?? []).map((i) => (i as { action: { label: string; data: string } }).action);

function expectSendable(m: { text: string; quickReply?: { items?: unknown[] } }) {
  expect(m.text.length).toBeGreaterThan(0);
  expect(m.text.length).toBeLessThanOrEqual(5000);
  expect(actions(m).length).toBeLessThanOrEqual(13);
  for (const a of actions(m)) {
    expect(a.label.length).toBeLessThanOrEqual(20);
    expect(a.data.length).toBeLessThanOrEqual(300);
  }
}

describe("similarMessage", () => {
  it("lists ingredients in both languages and offers explanation buttons", () => {
    const res = load("similar_full");
    const m = similarMessage(res);
    expectSendable(m);
    expect(m.text).toContain("イブプロフェン（이부프로펜）");
    expect(m.text).toContain(res.kr_similar[0].name);
    expect(m.text).toContain("日本の薬の成分（全成分");
    expect(m.text).toContain("薬剤師");
    expect(parseDrugPostback(actions(m)[0]!.data)).toEqual({ type: "ask", itemSeq: res.kr_similar[0].item_seq });
  });

  it("shows the Japanese caveat when ingredients are incomplete", () => {
    for (const name of ["similar_partial", "similar_panel_unknown"]) {
      const res = load(name);
      const m = similarMessage(res);
      expectSendable(m);
      expect(m.text).not.toContain("成分の構成が同じ");
      expect(m.text).toContain(res.notes_ja[0]);
    }
  });

  it("asks which product when ambiguous", () => {
    const res = load("similar_ambiguous");
    const m = similarMessage(res);
    expectSendable(m);
    expect(parseDrugPostback(actions(m)[0]!.data)).toEqual({ type: "pick", name: res.candidates[0] });
    expect(parseDrugPostback(actions(m).at(-1)!.data)).toEqual({ type: "none" });
  });

  it("handles not found and crude-only products", () => {
    for (const name of ["similar_not_found", "similar_crude"]) expectSendable(similarMessage(load(name)));
    expect(similarMessage(load("similar_crude")).text).toContain("漢方薬");
  });

  it("stays within the text limit and keeps the footer", () => {
    const res = load("similar_full");
    res.kr_similar[0].extra_unknown = Array.from({ length: 900 }, (_, i) => `성분${i}😀`);
    const m = similarMessage(res);
    expectSendable(m);
    expect(m.text.endsWith("薬剤師に見せてください。")).toBe(true);
    expect(m.text.isWellFormed()).toBe(true);
  });
});

describe("prescriptionMessage", () => {
  it("reports duplicates without calling anything safe", () => {
    const m = prescriptionMessage(load("prescription_duplicate"));
    expectSendable(m);
    expect(m.text).toContain("同じ成分があります");
    expect(m.text).toContain("確認できていない成分もあります");
    expect(m.text).not.toContain("安全");
  });

  it("handles an unreadable prescription", () => {
    expect(prescriptionMessage(load("prescription_none")).text).toContain("読み取れませんでした");
  });
});

describe("askMessage", () => {
  it("adds the source link and the AI notice", () => {
    const res = load("ask_ok");
    const m = askMessage(res);
    expectSendable(m);
    expect(m.text).toContain(res.answer);
    expect(m.text).toContain(res.product.url);
    expect(m.text).toContain("AIが作成した回答");
  });

  it("shows the original text when there is no answer", () => {
    const res = { ...load("ask_ok"), answer: null, answer_status: "failed" };
    const m = askMessage(res);
    expectSendable(m);
    expect(m.text).toContain(res.sources[0].text.slice(0, 20));
    expect(m.text).not.toContain("AIが作成した回答");
  });

  it("handles a product without a document", () => {
    expectSendable(askMessage(load("ask_no_document")));
    expectSendable(errorMessage());
  });
});

describe("createDrugClient", () => {
  it("posts JSON and turns failures into DrugApiError", async () => {
    const seen: string[] = [];
    const ok = createDrugClient({
      baseUrl: "http://example.test/",
      fetch: async (url, init) => {
        seen.push(`${String(url)} ${String(init?.body)}`);
        return new Response(JSON.stringify(load("similar_not_found")));
      },
    });
    expect((await ok.similar({ name: "x" })).status).toBe("not_found");
    expect(seen).toEqual(['http://example.test/v1/drug/similar {"name":"x"}']);

    const unavailable = createDrugClient({ fetch: async () => new Response("", { status: 503 }) });
    await expect(unavailable.ask({ question: "q" })).rejects.toMatchObject({ status: 503 });
    const offline = createDrugClient({ fetch: async () => Promise.reject(new Error("offline")) });
    await expect(offline.similar({ name: "x" })).rejects.toBeInstanceOf(DrugApiError);
  });

  it("ignores postbacks from other features", () => {
    expect(parseDrugPostback("action=ping")).toBeNull();
  });
});
