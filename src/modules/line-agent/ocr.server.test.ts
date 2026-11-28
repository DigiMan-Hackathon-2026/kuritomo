import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchLineImage } from "./ocr.server";

vi.mock("server-only", () => ({}));
afterEach(() => vi.unstubAllGlobals());

describe("LINE photo download", () => {
  it("assembles streamed image bytes without a content length", async () => {
    const response = new Response(new ReadableStream({
      start(stream) {
        stream.enqueue(Uint8Array.of(1, 2));
        stream.enqueue(Uint8Array.of(3));
        stream.close();
      },
    }));
    const fetchMock = vi.fn().mockResolvedValue(response);
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchLineImage("123", "test")).resolves.toEqual(Buffer.from([1, 2, 3]));
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("/123/content"), expect.objectContaining({ redirect: "error" }));
  });

  it("cancels a response that exceeds the byte limit midstream", async () => {
    const cancel = vi.fn();
    let pulled = 0;
    const response = new Response(new ReadableStream({
      pull(stream) {
        pulled++;
        stream.enqueue(new Uint8Array(1024 * 1024));
      },
      cancel,
    }));
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));
    await expect(fetchLineImage("123", "test")).resolves.toBeNull();
    expect(cancel).toHaveBeenCalledOnce();
    expect(pulled).toBeLessThanOrEqual(7);
  });
});
