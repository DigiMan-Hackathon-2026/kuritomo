/** kusuri-drug 응답 → LINE 일본어 텍스트 메시지. 약 이름과 성분명은 약사가 볼 수 있게 한국어를 함께 쓴다. */
import type { messagingApi } from "@line/bot-sdk";
import type { AskResponse, CautionKind, InfoResponse, Ingredient, PhotoResponse, PrescriptionResponse } from "./drug-client.js";

const TEXT_LIMIT = 5000;
const LABEL_LIMIT = 20;
const DATA_LIMIT = 300;
const MESSAGE_LIMIT = 5; // 한 번의 답장에 보낼 수 있는 메시지 수
const ACTION_LIMIT = 13;

const FOOTER = "※飲んでよいかどうかは判断していません。この画面とお薬の箱を薬剤師さんに見せてくださいね。";
const AI_FOOTER = "※AIが作成した回答です。誤りや抜けがあるかもしれないので、薬剤師さんに確認してくださいね。";
const CUT_NOTICE = "※長いため、ここには全部表示できていません。残りは原文で確認してください。";

const CAUTION_JA: Record<CautionKind, string> = {
  warning: "【警告】",
  do_not: "【使ってはいけない場合】",
  consult: "【使う前に相談が必要な場合】",
  pregnancy: "【妊娠・授乳】",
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

export type DrugPostback =
  | { type: "info"; itemSeq: string }
  | { type: "ask"; itemSeq: string }
  | { type: "none" };

/** 이 파일이 만든 버튼의 postback data를 해석한다. 다른 버튼이면 null. */
export function parseDrugPostback(data: string): DrugPostback | null {
  if (data === "drug:none") return { type: "none" };
  if (data.startsWith("drug:info:")) return { type: "info", itemSeq: data.slice("drug:info:".length) };
  if (data.startsWith("drug:ask:")) return { type: "ask", itemSeq: data.slice("drug:ask:".length) };
  return null;
}

const label = (i: Ingredient) => `${i.ja}（${i.ko}）`;

/** 긴 글을 줄 경계에서 나눠 여러 메시지로 만든다. 다 담지 못하면 잘렸다고 알린다. footer는 마지막 메시지에 붙인다. */
function pages(blocks: string[], footer: string, actions: messagingApi.Action[] = []): messagingApi.TextMessage[] {
  const room = TEXT_LIMIT - footer.length - CUT_NOTICE.length - 4;
  const out: string[] = [];
  let current = "";
  for (const [n, block] of blocks.entries()) {
    for (const [m, line] of block.split("\n").entries()) {
      const gap = current ? (m === 0 && n > 0 ? "\n\n" : "\n") : "";
      const piece = clip(line, room);
      if (current.length + gap.length + piece.length > room) {
        out.push(current);
        current = piece;
      } else current += gap + piece;
    }
  }
  if (current) out.push(current);
  const shown = out.slice(0, MESSAGE_LIMIT);
  const tail = out.length > MESSAGE_LIMIT ? `${CUT_NOTICE}\n${footer}` : footer;
  return shown.map((text, i) =>
    i < shown.length - 1 ? textMessage(text) : textMessage(`${text}\n\n${tail}`, undefined, actions),
  );
}

/** 분량은 기준(basis)이 있을 때만 붙인다. 기준 없이 보여 주면 1회 분량으로 오해할 수 있다. */
function ingredientBlock(
  known: Ingredient[],
  unknown: string[],
  amounts?: Record<string, string> | null,
  basis?: string | null,
): string {
  const shown = basis ? amounts : undefined;
  const rows = known.map((i) => `・${label(i)}${shown?.[i.code] ? ` ${shown[i.code]}` : ""}`);
  rows.push(...unknown.map((name) => `・${name}`));
  const note = known.some((i) => shown?.[i.code]) ? [`※分量は${basis}あたりの含有量です。1回の服用量を示すものではありません。`] : [];
  return ["【成分】", ...note, ...(rows.length ? rows : ["確認できません"])].join("\n");
}

/** 한국 약 안내. 길면 메시지가 여러 개가 되므로 배열로 돌려준다. */
export function infoMessage(res: InfoResponse): messagingApi.TextMessage[] {
  if (res.status === "ambiguous") {
    const shown = res.candidates.slice(0, ACTION_LIMIT - 1);
    const rows = shown.map((c, i) => `${i + 1}. ${c.name}${c.company ? `（${c.company}）` : ""}`);
    if (res.total > shown.length) rows.push(`ほかに${res.total - shown.length}件あります。名前を詳しく送ってください。`);
    const actions = shown.map((c, i) => button(`${i + 1}. ${c.name}`, `drug:info:${c.item_seq}`, c.name));
    actions.push(button("どれでもない", "drug:none", "どれでもない"));
    return [textMessage([res.message.ja, ...rows].join("\n"), undefined, actions)];
  }
  if (res.status === "not_found") return [textMessage(res.message.ja)];
  if (res.status === "no_product") return pages([res.message.ja, ingredientBlock(res.ingredients, [])], FOOTER);
  const link = `原文（韓国語）: ${res.product.url}`;
  if (res.status === "no_document") {
    const blocks = [res.product.name, ingredientBlock(res.ingredients, res.unrecognized_ingredients), res.message.ja];
    return pages(blocks, `${link}\n${FOOTER}`);
  }

  const effects = res.efficacy ?? res.source.efficacy;
  const cautions = res.cautions ?? res.source.cautions;
  const basis = res.per_ja ?? (res.per ? `「${res.per}」` : null);
  const blocks = [res.product.name, ingredientBlock(res.ingredients, res.unrecognized_ingredients, res.amounts, basis)];
  if (effects.length) blocks.push(["【効能】", ...effects].join("\n"));
  cautions.forEach((c, i) => {
    const heading = cautions[i - 1]?.kind === c.kind ? [] : [CAUTION_JA[c.kind]];
    blocks.push([...heading, c.title, ...c.items].join("\n"));
  });
  const actions = [button("この薬について質問", `drug:ask:${res.product.item_seq}`, "この薬について質問したいです")];
  return pages(blocks, [...res.notes_ja.map((n) => `※${n}`), link].join("\n"), actions);
}

export function prescriptionMessage(res: PrescriptionResponse | PhotoResponse): messagingApi.TextMessage {
  if (res.status !== "ok") return textMessage(res.message.ja);

  const actions: messagingApi.Action[] = [];
  const drugs = res.drugs.map((d, i) => {
    const n = `${i + 1}`;
    const choices = d.item_seq ? [] : (d.candidate_items ?? []).slice(0, 3);
    if (d.item_seq) actions.push(button(`説明を見る ${n}`, `drug:info:${d.item_seq}`, `${d.name ?? d.input}の説明`));
    choices.forEach((c, k) => actions.push(button(`${n}-${k + 1}. ${c.name}`, `drug:info:${c.item_seq}`, c.name)));
    const rows = [`${n}. ${d.status === "found" ? d.name : d.input}`];
    if (d.status === "found") {
      const ingredients = [...(d.ingredients ?? []).map(label), ...(d.unrecognized_ingredients ?? [])];
      rows.push(`・成分: ${ingredients.join("、") || "確認できません"}`);
    } else if (d.status === "ambiguous") rows.push("・候補が複数あります");
    else rows.push("・確認できませんでした");
    rows.push(...choices.map((c, k) => `　${n}-${k + 1}. ${c.name}`));
    return rows.join("\n");
  });

  const blocks = ["お薬の成分", ...drugs, res.notes_ja.join("\n")];
  return textMessage(blocks.join("\n\n"), FOOTER, actions.slice(0, ACTION_LIMIT));
}

export function askMessage(res: AskResponse): messagingApi.TextMessage {
  if (res.status === "no_document") return textMessage(res.message.ja);
  const link = `原文（韓国語）: ${res.product.url}`;
  if (res.answer) return textMessage(`${res.product.name}\n\n${res.answer}`, `${link}\n${AI_FOOTER}`);
  const sources = res.sources.slice(0, 2).map((s) => `[${s.section}] ${s.title}\n${s.text}`);
  const body = [res.product.name, "回答を作成できませんでした。下の韓国語の原文を薬剤師さんに見せてください。", ...sources];
  return textMessage(body.join("\n\n"), `${link}\n${FOOTER}`);
}

export function errorMessage(): messagingApi.TextMessage {
  return textMessage("ごめんなさい、今はお薬の情報を取得できません。薬剤師さんに確認してくださいね。");
}
