import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { createDrugClient, DrugApiError } from "../drug-client.js";
import { askMessage, errorMessage, infoMessage, parseDrugPostback, prescriptionMessage } from "../drug-messages.js";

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

describe("infoMessage", () => {
  const text = (ms: { text: string }[]) => ms.map((m) => m.text).join("\n");

  it("shows ingredients, efficacy and every caution line", () => {
    const res = load("info_ok");
    const ms = infoMessage(res);
    ms.forEach(expectSendable);
    expect(ms.length).toBeLessThanOrEqual(5);
    for (const c of res.cautions) for (const line of c.items) expect(text(ms)).toContain(line);
    expect(text(ms)).toContain("【成分】");
    expect(text(ms)).toContain("【効能】");
    expect(ms.at(-1)!.text).toContain(res.product.url);
    expect(parseDrugPostback(actions(ms.at(-1)!)[0]!.data)).toEqual({ type: "ask", itemSeq: res.product.item_seq });
  });

  it("never shows an amount without its basis", () => {
    const res = load("info_ok");
    const code = res.ingredients[0].code;
    Object.assign(res, { amounts: { [code]: "50mg" }, per: "이 약 100mL 중", per_ja: "100mL" });
    expect(text(infoMessage(res))).toContain("分量は100mLあたりの含有量です。1回の服用量を示すものではありません。");
    expect(text(infoMessage(res))).toContain("50mg");
    Object.assign(res, { per: "1,3층", per_ja: null });
    expect(text(infoMessage(res))).toContain("分量は「1,3층」あたり");
    Object.assign(res, { per: null });
    expect(text(infoMessage(res))).not.toContain("50mg");
    expect(text(infoMessage(res))).not.toContain("分量は");
  });

  it("splits long documents and says so when something is left out", () => {
    const res = load("info_ok");
    res.cautions[0].items = Array.from({ length: 60 }, (_, i) => `${i}:${"長".repeat(200)}`);
    const split = infoMessage(res);
    split.forEach(expectSendable);
    expect(split.length).toBeGreaterThan(1);
    expect(text(split)).toContain("59:長");
    expect(text(split)).not.toContain("全部表示できていません");

    res.cautions[0].items = Array.from({ length: 300 }, (_, i) => `${i}:${"長".repeat(200)}`);
    const cut = infoMessage(res);
    cut.forEach(expectSendable);
    expect(cut.length).toBe(5);
    expect(cut.at(-1)!.text).toContain("全部表示できていません");
    expect(cut.at(-1)!.text).toContain(res.product.url);
  });

  it("falls back to the Korean source when translation fails", () => {
    const res = load("info_ok");
    Object.assign(res, { translation: "failed", efficacy: null, cautions: null });
    expect(text(infoMessage(res))).toContain(res.source.cautions[0].items[0]);
  });

  it("lets the user pick a product", () => {
    const res = load("info_ambiguous");
    const [m] = infoMessage(res);
    expectSendable(m!);
    expect(parseDrugPostback(actions(m!)[0]!.data)).toEqual({ type: "info", itemSeq: res.candidates[0].item_seq });
  });

  it("handles products that cannot be identified", () => {
    for (const name of ["info_no_product", "info_not_found"]) infoMessage(load(name)).forEach(expectSendable);
  });
});

describe("prescriptionMessage", () => {
  it("offers an explanation button per drug", () => {
    const res = load("prescription_bag");
    const m = prescriptionMessage(res);
    expectSendable(m);
    expect(m.text).not.toContain("安全");
    expect(parseDrugPostback(actions(m)[0]!.data)).toEqual({ type: "info", itemSeq: res.drugs[0].item_seq });
  });

  it("stays within the text limit and keeps the footer", () => {
    const res = load("prescription_bag");
    res.drugs[0].unrecognized_ingredients = Array.from({ length: 900 }, (_, i) => `성분${i}😀`);
    const m = prescriptionMessage(res);
    expectSendable(m);
    expect(m.text.endsWith("薬剤師さんに見せてくださいね。")).toBe(true);
    expect(m.text.isWellFormed()).toBe(true);
  });

  it("handles an unreadable prescription", () => {
    expect(prescriptionMessage(load("prescription_none")).text).toContain("読み取れませんでした");
  });
});

describe("photo responses", () => {
  it("renders like a drug list and shows the message when nothing was read", () => {
    const res = load("prescription_bag");
    const m = prescriptionMessage({ ...res, read: [{ name: "x", strength: null }] });
    expectSendable(m);
    expect(parseDrugPostback(actions(m)[0]!.data)?.type).toBe("info");
    for (const status of ["no_drugs", "read_failed"] as const) {
      expect(prescriptionMessage({ status, message: { ja: "読めません", ko: "x" } }).text).toBe("読めません");
    }
  });

  it("posts the image to the photo endpoint", async () => {
    const seen: string[] = [];
    const client = createDrugClient({
      baseUrl: "http://example.test",
      fetch: async (url, init) => {
        seen.push(`${String(url)} ${String(init?.body)}`);
        return new Response(JSON.stringify({ status: "no_drugs", message: { ja: "a", ko: "b" } }));
      },
    });
    await client.photo({ image: "AAAA" });
    expect(seen).toEqual(['http://example.test/v1/drug/photo {"image":"AAAA"}']);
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
        return new Response(JSON.stringify(load("info_not_found")));
      },
    });
    expect((await ok.info({ name: "x" })).status).toBe("not_found");
    expect(seen).toEqual(['http://example.test/v1/drug/info {"name":"x"}']);

    const unavailable = createDrugClient({ fetch: async () => new Response("", { status: 503 }) });
    await expect(unavailable.ask({ question: "q" })).rejects.toMatchObject({ status: 503 });
    const offline = createDrugClient({ fetch: async () => Promise.reject(new Error("offline")) });
    await expect(offline.info({ name: "x" })).rejects.toBeInstanceOf(DrugApiError);
  });

  it("ignores postbacks from other features", () => {
    expect(parseDrugPostback("action=ping")).toBeNull();
  });
});
