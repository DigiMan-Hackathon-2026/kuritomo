import { afterEach, describe, expect, it, vi } from "vitest";
import { RecordingLineGateway } from "../line-agent/line/client";
import type { LineEvent } from "../line-agent/line/types";
import { MemoryAgentStore } from "../line-agent/store";
import { kusuriLookup } from "./adapters.server";
import { AnsimAgent, type DrugLookup, type MatchingLookup } from "./agent";
import { chikumyeonLookup, kurinikkuLookup } from "./matching.server";
import type { Event } from "./telemetry";

vi.mock("server-only", () => ({}));
afterEach(() => vi.unstubAllGlobals());

const item = { name: "타이레놀정500밀리그람(아세트아미노펜)", item_seq: "202106092" };
const clinic = {
  name: "예시클리닉", address: "서울 예시로 1", aliases: ["例クリニック"],
  opening: { url: "https://www.hira.or.kr/", checkedAt: "2026-11-28" },
};
function image(id: string, group = false): Extract<LineEvent, { type: "message" }> {
  return {
    type: "message", webhookEventId: id, timestamp: 0, replyToken: id,
    source: group ? { type: "group", groupId: "group", userId: "user" } : { type: "user", userId: "user" },
    message: { type: "image", id },
  };
}
function setup(matching?: MatchingLookup | null, clinicLookup = kurinikkuLookup(undefined),
  photos?: Pick<ConstructorParameters<typeof AnsimAgent>[0], "loadImage" | "clinicPhoto" | "drugPhoto">) {
  const names = new Map([["clinic", "例クリニック 서울 예시로 1 2층"], ["unclear", "例クリニック"], ["wrong-address", "例クリニック 서울 예시로 10"], ["sub-address", "例クリニック 서울 예시로 1-1"], ["decimal", "예시약정2.5mg"], ["medicine", "이름 홍길동 타이레놀 정 500밀리그램 아세트아미노펜"], ["ambiguous", "타이레놀정"]]);
  const readImage = vi.fn(async (id: string) => names.get(id) ?? null);
  const match = vi.fn<DrugLookup["match"]>(async ([input]) => input === "타이레놀정"
    ? [{ input, status: "found", item_seq: null, candidate_items: [item] }]
    : [{ ...item, input, status: "found", matched_by: "product_name" }]);
  const info = vi.fn<DrugLookup["info"]>(async () => ({
    status: "ok", product: item, ingredients: [{ ko: "아세트아미노펜", ja: "アセトアミノフェン" }],
    source: { efficacy: ["공식 원문"], cautions: [] },
  }));
  const line = new RecordingLineGateway();
  const events: Event[] = [];
  const agent = new AnsimAgent({
    line, store: new MemoryAgentStore(), clock: () => "2026-11-28T00:00:00Z",
    readImage, clinics: async () => [clinic], drugs: { match, info }, clinicLookup, matching, report: (event) => events.push(event), ...photos,
  });
  const output = () => line.sent.map(({ message }) => message.type === "text" ? message.text : message.altText).join("\n");
  return { agent, readImage, match, info, output, line, events };
}

function textEvent(id: string, text: string): LineEvent {
  return { ...image(id), type: "message", message: { type: "text", id, text } };
}

describe("찍으면 안심 LINE flow", () => {
  it("sends only the selected photo type to a team reader and keeps clinic results provisional", async () => {
    const bytes = Buffer.from("image");
    const clinicPhoto = vi.fn(async () => ({ candidates: [clinic], confirmed: clinic }));
    const drugPhoto = vi.fn(async () => []);
    const { agent, readImage, output } = setup(null, null, { loadImage: async () => bytes, clinicPhoto, drugPhoto });
    await agent.handleEvent(textEvent("clinic-choice", "クリニック広告の写真を確認 · 클리닉 광고 사진 확인"));
    await agent.handleEvent(image("first-photo"));
    expect(clinicPhoto).toHaveBeenCalledExactlyOnceWith(bytes);
    expect(drugPhoto).not.toHaveBeenCalled();
    expect(readImage).not.toHaveBeenCalled();
    expect(output()).toContain("지점을 확인하지 못했어요");
    expect(output()).not.toContain("심평원 자료에서 확인");
    await agent.handleEvent(image("unclear"));
    expect(readImage).toHaveBeenCalledTimes(1);
    expect(clinicPhoto).toHaveBeenCalledTimes(1);
  });

  it("uses Kusuri photo matches and falls back to local OCR with the same bytes on a reader failure", async () => {
    const bytes = Buffer.from("image");
    const drugPhoto = vi.fn<NonNullable<DrugLookup["photo"]>>()
      .mockResolvedValueOnce([{ ...item, input: "타이레놀정500밀리그람", status: "found", matched_by: "product_name" }])
      .mockRejectedValueOnce(new Error("Reader offline"));
    const { agent, readImage, match, info, output } = setup(null, null, { loadImage: async () => bytes, drugPhoto });
    const choose = (id: string) => textEvent(id, "薬の箱の写真を確認 · 약 포장 사진 확인");
    await agent.handleEvent(choose("drug-choice"));
    await agent.handleEvent(image("drug-photo"));
    expect(info).toHaveBeenCalledWith(item.item_seq);
    expect(match).not.toHaveBeenCalled();
    expect(readImage).not.toHaveBeenCalled();
    await agent.handleEvent(choose("drug-retry"));
    await agent.handleEvent(image("medicine"));
    expect(readImage).toHaveBeenCalledWith("medicine", expect.anything(), bytes);
    expect(match).toHaveBeenCalledTimes(1);
    expect(output()).toContain("의약품 공식 정보");
  });

  it.each([4, 10])("shows all %i products from one Kusuri photo within LINE's reply limit", async (count) => {
    const products = Array.from({ length: count }, (_, index) => ({
      input: `테스트약${index}정`, name: `테스트약${index}정`, item_seq: String(100000000 + index),
      status: index < 2 ? "ambiguous" : "found", matched_by: "product_name",
    }));
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ status: "ok", drugs: products })));
    const { agent, info, line, output, readImage } = setup(null, null, {
      loadImage: async () => Buffer.from("image"),
      drugPhoto: kusuriLookup("http://127.0.0.1:8100")?.photo,
    });
    info.mockImplementation(async (code) => ({
      status: "ok",
      product: products.find(({ item_seq }) => item_seq === code)!,
      ingredients: [{ ko: "시험 성분", ja: "試験用の成分" }],
      source: { efficacy: ["공식 원문".repeat(400)], cautions: [] },
    }));
    await agent.handleEvent(textEvent("photo-mode", "薬の箱の写真を確認 · 약 포장 사진 확인"));
    const before = line.sent.length;
    await agent.handleEvent(image("many-products"));
    const reply = line.sent.slice(before).map(({ message }) => message);
    expect(reply).toHaveLength(5);
    expect(reply.every((item) => item.type === "text" && item.text.length <= 5000)).toBe(true);
    expect(info).toHaveBeenCalledTimes(count - 2);
    expect(readImage).not.toHaveBeenCalled();
    for (const product of products) expect(output()).toContain(product.name);
    expect(output()).toContain("itemSeq=100000003");
    expect(output()).not.toContain("itemSeq=100000000");
    expect(reply.at(-1)).toMatchObject({ type: "text", text: expect.stringContaining("약사에게 보여줄 질문"), quickReply: expect.anything() });
  });

  it("answers clinic then medicine photos in one chat, using the confirmed product code", async () => {
    const { agent, match, info, output } = setup();
    await agent.handleEvent(image("clinic"));
    await agent.handleEvent(image("medicine"));
    expect(output()).toContain("접수처에 보여줄 질문");
    expect(output()).toContain("약사에게 보여줄 질문");
    expect(match).toHaveBeenCalledWith(["타이레놀 정 500밀리그램"]);
    expect(info).toHaveBeenCalledWith(item.item_seq);
    expect(output()).toContain("공식 원문");
    expect(output()).not.toContain("홍길동");
  });

  it("asks for branch and strength details and ignores group photos and duplicate webhook events", async () => {
    const { agent, readImage, info, output } = setup();
    await agent.handleEvent(image("clinic", true));
    await agent.handleEvent(image("unclear"));
    await agent.handleEvent(image("unclear"));
    await agent.handleEvent(image("ambiguous"));
    expect(readImage.mock.calls.map(([id]) => id)).toEqual(["unclear", "ambiguous"]);
    expect(output()).not.toContain("심평원 자료에서 확인");
    expect(output()).toContain("지점을 확인하지 못했어요");
    expect(output()).toContain("제품을 특정하지 못했어요");
    expect(info).not.toHaveBeenCalled();
  });
  it("answers bilingual text commands with a bang and accepts earlier command forms", async () => {
    const { agent, readImage, match, info, output } = setup();
    await agent.handleEvent(textEvent("clinic-command", "!클리닉 예시클리닉 서울 예시로 1"));
    await agent.handleEvent(textEvent("clinic-command-ja", "！クリニック 例クリニック 서울 예시로 1"));
    await agent.handleEvent(textEvent("drug-command", "!약 타이레놀정500밀리그람"));
    await agent.handleEvent(textEvent("drug-command-ja", "!薬 타이레놀정500밀리그람"));
    await agent.handleEvent(textEvent("legacy-command", "약 타이레놀정500밀리그람"));
    expect(output().match(/심평원 자료에서 확인/g)).toHaveLength(2);
    expect(match).toHaveBeenCalledTimes(3);
    expect(info).toHaveBeenCalledWith(item.item_seq);
    expect(readImage).not.toHaveBeenCalled();
  });

  it("looks up a named clinic from Korean and Japanese questions without sending the surrounding text", async () => {
    const lookup = vi.fn(async () => ({ candidates: [clinic], confirmed: clinic }));
    const { agent, output } = setup(null, lookup);
    await agent.handleEvent(textEvent("natural-clinic-ko", "혹시 예시클리닉 주소 알려줘"));
    await agent.handleEvent(textEvent("natural-clinic-ja", "すみません、例クリニックの住所はどこですか？"));
    expect(lookup.mock.calls).toEqual([["예시클리닉"], ["例クリニック"]]);
    expect(output().match(/지점을 확인하지 못했어요/g)).toHaveLength(2);
    expect(output()).not.toContain("심평원 자료에서 확인");
    await agent.handleEvent(textEvent("natural-clinic-address", "예시클리닉 서울 예시로 1"));
    expect(output()).toContain("심평원 자료에서 확인");
  });

  it("routes spaced and mistyped clinic names in information and visit requests", async () => {
    const hongdae = { ...clinic, name: "홍대아이디의원", address: "서울 마포구 양화로 140" };
    const lookup = vi.fn(async () => ({ candidates: [hongdae], confirmed: hongdae }));
    const { agent, output } = setup(null, lookup);
    await agent.handleEvent(textEvent("spaced-clinic", "홍대아이디 의원 정보"));
    await agent.handleEvent(textEvent("mistyped-clinic", "홍대아이디ㅣ 의원 가고싶어"));
    expect(lookup.mock.calls).toEqual([["홍대아이디 의원"], ["홍대아이디ᅵ 의원"]]);
    expect(output().match(/홍대아이디의원/g)).toHaveLength(2);
    expect(output()).not.toContain("심평원 자료에서 확인");
  });

  it("looks up the product in a natural-language question and leaves unrelated text in help", async () => {
    const { agent, match, info, output } = setup();
    await agent.handleEvent(textEvent("natural-drug-ko", "타이레놀정 500mg 성분이 뭐야?"));
    await agent.handleEvent(textEvent("natural-drug-ja", "타이레놀정500밀리그람の成分は何ですか？"));
    await agent.handleEvent(textEvent("natural-unrelated", "내일 서울 일정 알려줘"));
    expect(match.mock.calls).toEqual([[["타이레놀정 500mg"]], [["타이레놀정500밀리그람"]]]);
    expect(info).toHaveBeenCalledTimes(2);
    expect(output()).toContain("의약품 공식 정보");
    expect(output()).toContain("클리닉 광고나 약 포장 사진을 보내 주세요");
  });

  it("requires the full clinic building number", async () => {
    const { agent, output } = setup();
    await agent.handleEvent(image("wrong-address"));
    await agent.handleEvent(image("sub-address"));
    expect(output()).not.toContain("심평원 자료에서 확인");
    expect(output().match(/지점을 확인하지 못했어요/g)).toHaveLength(2);
  });

  it("keeps a decimal strength distinct from the larger strength", async () => {
    const { agent, match, info, output } = setup();
    match.mockResolvedValueOnce([{ input: "예시약정2.5mg", status: "found", matched_by: "product_name", name: "예시약정25밀리그램", item_seq: "202106092" }]);
    await agent.handleEvent(image("decimal"));
    expect(info).not.toHaveBeenCalled();
    expect(output()).toContain("제품을 특정하지 못했어요");
  });

  it("uses a model clinic match but asks for the branch when the address is absent", async () => {
    const row = { name: "다른의원", address: "서울 다른로 13", ykiho: "ABC123" };
    const fetchMock = vi.fn(async () => Response.json({
      card_code: "confirm", top1: row, candidates: [row],
      blocked: { out_of_scope: false, branch_unclear: false, short_acronym: false },
    }));
    vi.stubGlobal("fetch", fetchMock);
    const { agent, readImage, output } = setup(chikumyeonLookup("http://127.0.0.1:8101"));
    readImage.mockResolvedValueOnce("別の医院").mockResolvedValueOnce("別の医院 서울 다른로 13");
    await agent.handleEvent(image("model-unclear"));
    expect(output()).toContain("지점을 확인하지 못했어요");
    expect(output()).not.toContain("심평원 자료에서 확인");
    await agent.handleEvent(image("model-address"));
    expect(output()).toContain("심평원 자료에서 확인");
    expect(output()).toContain("ykiho=ABC123");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("never requests drug details for model candidates or a different strength", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(Response.json({ card_code: "candidates", top1: item, candidates: [item] }))
      .mockResolvedValueOnce(Response.json({ card_code: "confirm", source: "model", top1: item, candidates: [item] }));
    vi.stubGlobal("fetch", fetchMock);
    const { agent, match, info, output } = setup(chikumyeonLookup("http://127.0.0.1:8101"));
    match.mockResolvedValue([]);
    await agent.handleEvent(image("medicine"));
    await agent.handleEvent(image("ambiguous"));
    expect(info).not.toHaveBeenCalled();
    expect(output()).toContain("제품을 특정하지 못했어요");
    expect(fetchMock.mock.calls.map(([url, options]) => [url.pathname, JSON.parse(options.body).front]))
      .toEqual([["/drug", "타이레놀 정 500밀리그램"], ["/drug", "타이레놀정"]]);
  });

  it("keeps the catalog recovery when the model service fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("Unavailable")));
    const { agent, output } = setup(chikumyeonLookup("http://127.0.0.1:8101"));
    await agent.handleEvent(image("unclear"));
    expect(output()).toContain("지점을 확인하지 못했어요");
    expect(output()).toContain(clinic.name);
  });

  it("uses the authenticated Kurinikku reading API and still requires the branch address", async () => {
    const fetchMock = vi.fn(async () => Response.json({
      status: "confirmed",
      clinic: { name: "다른의원", address: "서울 다른로 13", id: "KURI123", ref_date: "2026-09-01" },
    }));
    vi.stubGlobal("fetch", fetchMock);
    const { agent, readImage, output } = setup(null, kurinikkuLookup("http://127.0.0.1:8000", "fixture"));
    readImage.mockResolvedValueOnce("別の医院").mockResolvedValueOnce("別の医院 서울 다른로 13");
    await agent.handleEvent(image("kurinikku-retry"));
    expect(output()).toContain("지점을 확인하지 못했어요");
    expect(output()).not.toContain("ykiho=");
    await agent.handleEvent(image("kurinikku-confirmed"));
    expect(output()).toContain("ykiho=KURI123");
    expect(output()).toContain("2026-09-01");
    expect(fetchMock).toHaveBeenCalledWith(new URL("http://127.0.0.1:8000/v1/clinic/identify-reading"), expect.objectContaining({
      headers: { "content-type": "application/json", authorization: "Bearer fixture" },
      body: JSON.stringify({ clinic_name: "別の医院" }),
    }));
  });

  it("skips both upstreams for an exact local clinic address", async () => {
    const fetchMock = vi.fn().mockRejectedValue(new Error("Unexpected upstream call"));
    vi.stubGlobal("fetch", fetchMock);
    const { agent, output } = setup(chikumyeonLookup("http://127.0.0.1:8101"), kurinikkuLookup("http://127.0.0.1:8000"));
    await agent.handleEvent(image("clinic"));
    expect(fetchMock).not.toHaveBeenCalled();
    expect(output()).toContain("심평원 자료에서 확인");
  });

  it("records a Kurinikku outage before tracing a safe model fallback", async () => {
    const row = { name: "다른의원", address: "서울 다른로 13", ykiho: "ABC123" };
    const fetchMock = vi.fn().mockRejectedValueOnce(new Error("Endpoint down"))
      .mockResolvedValueOnce(Response.json({ card_code: "candidates", candidates: [row] }));
    vi.stubGlobal("fetch", fetchMock);
    const { agent, readImage, output, events } = setup(chikumyeonLookup("http://127.0.0.1:8101"), kurinikkuLookup("http://127.0.0.1:8000"));
    readImage.mockResolvedValueOnce("別の医院");
    await agent.handleEvent(image("fallback"));
    expect(output()).toContain("지점을 확인하지 못했어요");
    expect(output()).not.toContain("심평원 자료에서 확인");
    expect(events).toEqual(expect.arrayContaining([
      expect.objectContaining({ stage: "kurinikku", outcome: "error" }),
      expect.objectContaining({ stage: "clinic_model", outcome: "ok" }),
    ]));
  });

  it("correlates only operational data and records a LINE reply failure", async () => {
    const { agent, events, line } = setup();
    vi.spyOn(line, "reply").mockRejectedValueOnce(new Error("Secret upstream text"));
    await expect(agent.handleEvent(image("medicine"))).rejects.toThrow();
    expect(new Set(events.map(({ id }) => id)).size).toBe(1);
    expect(events.map(({ stage, outcome }) => [stage, outcome])).toEqual([
      ["received", "ok"], ["deduplication", "ok"], ["clinic_lookup", "empty"],
      ["drug_match", "ok"], ["drug_info", "ok"], ["reply", "error"], ["total", "error"],
    ]);
    for (const event of events) expect(Object.keys(event).sort()).toEqual(["at", "id", "ms", "outcome", "stage"]);
    expect(JSON.stringify(events)).not.toMatch(/Secret upstream text|타이레놀|홍길동|medicine/);
  });
});
