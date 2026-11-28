import "server-only";

import { readFile } from "node:fs/promises";
import { MAX_DRUG_PHOTO_NAMES, type Clinic, type DrugLookup } from "./agent";

function readPhotoNames(rows: unknown, field: "name" | "input"): string[] {
  if (!Array.isArray(rows)) return [];
  return rows.map((row) => row?.[field])
    .filter((value): value is string => typeof value === "string" && value.trim().length > 0 && value.length <= 160)
    .slice(0, MAX_DRUG_PHOTO_NAMES);
}

function source(value: unknown): boolean {
  if (!value || typeof value !== "object") return false;
  const { url, checkedAt } = value as { url?: unknown; checkedAt?: unknown };
  if (typeof url !== "string" || typeof checkedAt !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(checkedAt)) return false;
  const parsed = URL.parse(url);
  if (parsed?.protocol !== "https:") return false;
  return /(^|\.)(data\.go\.kr|hira\.or\.kr|medicalkorea\.or\.kr|khidi\.or\.kr)$/.test(parsed.hostname);
}

function clinic(value: unknown): value is Clinic {
  if (!value || typeof value !== "object") return false;
  const row = value as Partial<Clinic>;
  return typeof row.name === "string" && row.name.trim().length > 0
    && typeof row.address === "string" && row.address.trim().length > 0
    && Array.isArray(row.aliases) && row.aliases.every((alias) => typeof alias === "string")
    && source(row.opening)
    && (row.foreignRegistration === undefined || source(row.foreignRegistration));
}

export function clinicCatalog(path: string | undefined) {
  let catalog: Clinic[] | undefined;
  return async () => {
    if (!path) return [];
    if (catalog) return catalog;
    const rows: unknown = JSON.parse(await readFile(path, "utf8"));
    if (!Array.isArray(rows) || !rows.every(clinic)) throw new Error("Invalid clinic catalog");
    catalog = rows;
    return catalog;
  };
}

export function kusuriLookup(value: string | undefined): DrugLookup | null {
  if (!value) return null;
  const origin = URL.parse(value)?.origin;
  if (!origin || !/^https?:\/\//.test(origin)) throw new Error("Invalid Kusuri URL");
  const post = async (path: string, body: object) => {
    const response = await fetch(new URL(path, origin), {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
      redirect: "error",
      signal: AbortSignal.timeout(path.endsWith("/photo") ? 25_000 : path.endsWith("/info") ? 20_000 : 5_000),
    });
    if (!response.ok) throw new Error("Kusuri lookup failed");
    return response.json();
  };
  return {
    async photo(image) {
      const result = await post("/v1/drug/photo", { image: image.toString("base64") });
      const readings = readPhotoNames(result.read, "name");
      if (readings.length || result.status !== "ok") return readings;
      return readPhotoNames(result.drugs, "input");
    },
    async match(names) {
      const result = await post("/v1/drug/prescription", { drugs: names });
      return result.status === "ok" && Array.isArray(result.drugs) ? result.drugs : [];
    },
    async info(code) {
      const result = await post("/v1/drug/info", { item_seq: code });
      return (result.status === "ok" || result.status === "no_document") && result.product && Array.isArray(result.ingredients) ? result : null;
    },
  };
}
