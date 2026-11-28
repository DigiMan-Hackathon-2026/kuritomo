import { describe, expect, it, vi } from "vitest";
import { RecordingLineGateway } from "../line-agent/line/client";
import type { LineEvent } from "../line-agent/line/types";
import { MemoryAgentStore } from "../line-agent/store";
import { AnsimAgent, type DrugLookup } from "./agent";
import type { Event } from "./telemetry";

const item = { name: "타이레놀정500밀리그람(아세트아미노펜)", item_seq: "202106092" };
const clinic = {
  name: "예시클리닉", address: "서울 예시로 1", aliases: ["例クリニック"],
  opening: { url: "https://www.hira.or.kr/", checkedAt: "2026-11-28" },
};
function image(id: string, group = false): LineEvent {
  return {
    type: "message", webhookEventId: id, timestamp: 0, replyToken: id,
    source: group ? { type: "group", groupId: "group", userId: "user" } : { type: "user", userId: "user" },
    message: { type: "image", id },
  };
}
function setup() {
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
    readImage, clinics: async () => [clinic], drugs: { match, info }, report: (event) => events.push(event),
  });
  const output = () => line.sent.map(({ message }) => message.type === "text" ? message.text : message.altText).join("\n");
  return { agent, readImage, match, info, output, line, events };
}

describe("찍으면 안심 LINE flow", () => {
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
