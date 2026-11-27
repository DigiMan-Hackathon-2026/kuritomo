/** kusuri-drug 응답 → LINE 일본어 텍스트 메시지. 약 이름과 성분명은 약사가 볼 수 있게 한국어를 함께 쓴다. */
import type { messagingApi } from "@line/bot-sdk";
import type { AskResponse, Ingredient, KrDrug, OverlapStatus, PrescriptionResponse, SimilarResponse } from "./drug-client.js";

const TEXT_LIMIT = 5000;
const LABEL_LIMIT = 20;
const DATA_LIMIT = 300;
const SHOWN = 3;

const FOOTER = "※服用できるかどうかは判断していません。この画面と薬の箱を薬剤師に見せてください。";
const AI_FOOTER = "※AIが作成した回答です。誤りや抜けがある可能性があります。薬剤師に確認してください。";

const FORM_JA: Record<string, string> = {
  oral: "内服薬",
  patch: "貼り薬",
  topical: "外用薬",
  eye: "目薬",
  nasal: "点鼻薬",
  suppository: "坐薬",
  injection: "注射",
};

const OVERLAP_JA: Record<OverlapStatus, string> = {
  duplicate: "同じ成分があります。薬剤師に相談してください。",
  same_class: "同じ種類の成分があります。薬剤師に相談してください。",
  no_overlap_found: "同じ成分は見つかりませんでした（飲み合わせの確認ではありません）。",
  cannot_confirm: "重なりは確認できませんでした。薬剤師に確認してください。",
  not_checked: "日本の薬とは比較していません。",
};

/** 서로게이트 쌍을 자르지 않고 UTF-16 길이를 max 이하로 줄인다. */
function clip(text: string, max: number): string {
  if (text.length <= max) return text;
  let cut = text.slice(0, max - 1);
  if (/[\uD800-\uDBFF]$/.test(cut)) cut = cut.slice(0, -1);
  return `${cut}…`;
}

function textMessage(body: string, footer?: string, actions: messagingApi.Action[] = []): messagingApi.TextMessage {
  const text = footer ? `${clip(body, TEXT_LIMIT - footer.length - 2)}\n\n${footer}` : clip(body, TEXT_LIMIT);
  const message: messagingApi.TextMessage = { type: "text", text };
  if (actions.length > 0) message.quickReply = { items: actions.map((action) => ({ type: "action", action })) };
  return message;
}

function button(label: string, data: string, displayText: string): messagingApi.Action {
  return { type: "postback", label: clip(label, LABEL_LIMIT), data, displayText: clip(displayText, DATA_LIMIT) };
}

export type DrugPostback = { type: "pick"; name: string } | { type: "ask"; itemSeq: string } | { type: "none" };

/** 이 파일이 만든 버튼의 postback data를 해석한다. 다른 버튼이면 null. */
export function parseDrugPostback(data: string): DrugPostback | null {
  if (data === "drug:none") return { type: "none" };
  if (data.startsWith("drug:pick:")) return { type: "pick", name: data.slice("drug:pick:".length) };
  if (data.startsWith("drug:ask:")) return { type: "ask", itemSeq: data.slice("drug:ask:".length) };
  return null;
}

const label = (i: Ingredient) => `${i.ja}（${i.ko}）`;
const list = (items: Ingredient[]) => items.map(label).join("、");

function drugBlock(drug: KrDrug, index: number): string {
  const lines = [`${index}. ${drug.name}`, drug.tier === "same" ? "・成分の構成が同じ" : "・一部の成分が同じ"];
  lines.push(`・同じ成分: ${list(drug.matched)}`);
  if (drug.missing.length) lines.push(`・含まれない成分: ${list(drug.missing)}`);
  const extra = [...drug.extra.map(label), ...drug.extra_unknown];
  if (extra.length) lines.push(`・ほかの成分: ${extra.join("、")}`);
  const amounts = drug.matched.flatMap((i) => (drug.amounts?.[i.code] ? [`${i.ja} ${drug.amounts[i.code]}`] : []));
  if (amounts.length) lines.push(`・含有量: ${amounts.join("、")}${drug.per ? `（${drug.per}）` : ""}`);
  if (drug.form_match === false) lines.push(`・剤形が違います（${FORM_JA[drug.form ?? ""] ?? "不明"}）`);
  if (drug.caveat_ja) lines.push(`・注意: ${drug.caveat_ja}`);
  if (drug.same_composition.count > 0) lines.push(`・同じ構成の薬がほかに${drug.same_composition.count}件`);
  return lines.join("\n");
}

export function similarMessage(res: SimilarResponse): messagingApi.TextMessage {
  if (res.status === "ambiguous") {
    const actions = res.candidates.map((name) => button(name, `drug:pick:${name}`.slice(0, DATA_LIMIT), name));
    actions.push(button("どれでもない", "drug:none", "どれでもない"));
    const names = res.candidates.map((name, i) => `${i + 1}. ${name}`).join("\n");
    return textMessage(`${res.message.ja}\n${names}`, undefined, actions);
  }
  if (res.status === "not_found") return textMessage(res.message.ja);

  const notes = res.notes_ja ?? [];
  if (res.status === "unsupported_crude") return textMessage("漢方薬は成分の比較に対応していません。", FOOTER);
  if (res.status === "no_ingredients") {
    return textMessage(["成分を確認できませんでした。", ...notes].join("\n"), FOOTER);
  }

  const jp = res.jp;
  const parts: string[] = [`${jp?.name ? `「${jp.name}」` : "読み取った成分"}と成分を比べた韓国の薬`];
  const shown = res.kr_similar.slice(0, SHOWN);
  if (shown.length) {
    parts.push(...shown.map((drug, i) => drugBlock(drug, i + 1)));
  } else {
    parts.push("同じ成分の市販薬は見つかりませんでした。");
    const similar = res.kr_same_class.slice(0, SHOWN);
    if (similar.length) {
      parts.push(["成分は違いますが、同じ種類の薬:", ...similar.map((d) => `・${d.name}: ${list(d.kr_ingredients)}`)].join("\n"));
    }
  }
  const rx = res.kr_rx_same?.slice(0, 2) ?? [];
  if (rx.length) parts.push(`同じ成分で韓国では処方薬: ${rx.map((d) => d.name).join("、")}`);

  if (jp?.ingredients?.length) {
    const scope = jp.ingredients_scope === "full" ? "全成分" : "一部の成分のみ";
    const rows = jp.ingredients.map((i) => `・${label(i)}${i.amount ? ` ${i.amount}` : ""}`);
    parts.push([`日本の薬の成分（${scope}${jp.basis ? `、${jp.basis}` : ""}）`, ...rows].join("\n"));
  }
  if (jp?.carry_candidates?.length) {
    parts.push(`持ち込みに注意が必要な可能性がある成分（要確認）: ${jp.carry_candidates.join("、")}`);
  }
  if (notes.length) parts.push(notes.join("\n"));

  const asks = shown.length ? shown : res.kr_same_class.slice(0, SHOWN);
  const actions = asks.map((d, i) => button(`説明を聞く ${i + 1}`, `drug:ask:${d.item_seq}`, `${d.name}の説明`));
  return textMessage(parts.join("\n\n"), FOOTER, actions);
}

export function prescriptionMessage(res: PrescriptionResponse): messagingApi.TextMessage {
  if (res.status === "no_drugs") return textMessage(res.message.ja);

  const drugs = res.drugs.map((d, i) => {
    if (d.status === "found") {
      const ingredients = [...(d.ingredients ?? []).map(label), ...(d.unrecognized_ingredients ?? [])];
      return `${i + 1}. ${d.name}\n・成分: ${ingredients.join("、") || "確認できません"}`;
    }
    if (d.status === "ambiguous") return `${i + 1}. ${d.input}\n・候補が複数あります: ${(d.candidates ?? []).join(" / ")}`;
    return `${i + 1}. ${d.input}\n・確認できませんでした`;
  });

  const { overlap } = res;
  const lines = [`日本の薬との重なり: ${OVERLAP_JA[overlap.status]}`];
  for (const d of overlap.duplicates) lines.push(`・${label(d.ingredient)}: ${d.kr_drug} ／ ${d.jp_drug}`);
  for (const s of overlap.same_class) {
    lines.push(`・${s.kr_drug} の ${label(s.kr_ingredient)} と ${s.jp_drug} の ${label(s.jp_ingredient)}`);
  }
  if ((overlap.status === "duplicate" || overlap.status === "same_class") && !overlap.complete) {
    lines.push("確認できていない成分もあります。");
  }
  for (const m of res.my_jp.filter((m) => m.status !== "found")) {
    lines.push(`・日本の薬「${m.input}」は特定できませんでした`);
  }

  return textMessage(["処方薬の成分", ...drugs, lines.join("\n"), res.notes_ja.join("\n")].join("\n\n"), FOOTER);
}

export function askMessage(res: AskResponse): messagingApi.TextMessage {
  if (res.status === "no_document") return textMessage(res.message.ja);
  const link = `原文（韓国語）: ${res.product.url}`;
  if (res.answer) return textMessage(`${res.product.name}\n\n${res.answer}`, `${link}\n${AI_FOOTER}`);
  const sources = res.sources.slice(0, 2).map((s) => `[${s.section}] ${s.title}\n${s.text}`);
  const body = [res.product.name, "回答を作成できませんでした。下の韓国語の原文を薬剤師に見せてください。", ...sources];
  return textMessage(body.join("\n\n"), `${link}\n${FOOTER}`);
}

export function errorMessage(): messagingApi.TextMessage {
  return textMessage("現在、薬の情報を取得できません。薬剤師に確認してください。");
}
