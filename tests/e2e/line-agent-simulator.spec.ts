import { expect, test } from "@playwright/test";

// Runs the LINE agent through the browser simulator with scripted test shops:
// request → candidates → phone approval → 19:00 offer → next shop → confirmed card.
test("LINE agent books a test shop through the simulator", async ({ page }) => {
  test.setTimeout(60_000);
  await page.goto("/dev/line-agent");
  await expect(page.getByRole("heading", { name: /LINE 秘書シミュレーター/ })).toBeVisible();

  const input = page.getByLabel("メッセージ");
  await input.fill("新村で2人、サムギョプサルが食べたいです");
  await page.getByRole("button", { name: "送信" }).click();

  await expect(page.getByText("2名の候補です", { exact: false })).toBeVisible();
  await expect(page.getByText(/ソルレイム|トンブル|コギチャンゴ/).first()).toBeVisible();

  await page.getByRole("button", { name: "AIに任せる" }).click();
  await expect(page.getByText("予約名を送ってください", { exact: false })).toBeVisible();
  await input.fill("サトウ");
  await page.getByRole("button", { name: "送信" }).click();

  await expect(page.getByText("この内容でAIに任せますか？").first()).toBeVisible();
  await expect(page.getByText("予約名 サトウ", { exact: false })).toBeVisible();
  await expect(page.getByText("テスト通話です", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "この内容で任せる" }).click();

  await expect(page.getByText("に電話しています", { exact: false }).first()).toBeVisible();
  // Seolleim is full, then Donbul only has 19:00; without a deadline the requester decides.
  await expect(page.getByText("19:00の提案", { exact: false })).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: "ほかのお店に電話" }).click();
  // A fresh approval card comes for the remaining shops; the old one no longer works.
  const approve = page.getByRole("button", { name: "この内容で任せる" });
  await expect(approve).toHaveCount(2);
  await approve.last().click();
  await expect(page.getByText("予約が取れました（テスト）")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("予約時間")).toBeVisible();
  await expect(page.getByText("サトウ", { exact: true }).last()).toBeVisible();

  // The operations console plays the call back with Japanese labels and the result.
  await page.goto("/dev/line-agent/console");
  await expect(page.getByRole("heading", { name: "AI電話コンソール" })).toBeVisible();
  await expect(page.getByText("お客様が承認した条件")).toBeVisible();
  await expect(page.getByText(/予約成立 \d{2}:\d{2}/)).toBeVisible({ timeout: 30_000 });
});

// The demo opening: a shared NAVER Map link → "can we go today?" → AI calls.
test("LINE agent checks a linked shop for today and calls it", async ({ page }) => {
  test.setTimeout(60_000);
  await page.goto("/dev/line-agent");
  const input = page.getByLabel("メッセージ");
  await input.fill("このお店、今日2人で行ける？20時までに弘大のライブ会場に着きたい https://map.naver.com/p/entry/place/31737840");
  await page.getByRole("button", { name: "送信" }).click();

  await expect(page.getByText("リンクから「ソルレイム・サムギョプサル", { exact: false })).toBeVisible();
  await expect(page.getByText("今日 2名で行けるか、確認が必要です")).toBeVisible();
  await expect(page.getByText("NAVER Place", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "AIに任せる" }).click();
  await expect(page.getByText("予約名を送ってください", { exact: false })).toBeVisible();
  await input.fill("サトウ");
  await page.getByRole("button", { name: "送信" }).click();
  await expect(page.getByText("1. ソルレイム・サムギョプサル")).toBeVisible();
  await page.getByRole("button", { name: "この内容で任せる" }).click();

  // Seolleim is full and Donbul only has 19:00 (too late): the agent moves on by itself until one accepts.
  await expect(page.getByText("次のお店に電話します", { exact: false })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("予約が取れました（テスト）")).toBeVisible({ timeout: 20_000 });
});

test("retired web and PWA routes return 404", async ({ request }) => {
  for (const path of ["/quests", "/subway", "/station-album", "/mobile-preview", "/go", "/manifest.webmanifest", "/api/v1/quests/nearby"]) {
    expect((await request.get(path)).status()).toBe(404);
  }
  expect((await request.get("/")).status()).toBe(200);
});
