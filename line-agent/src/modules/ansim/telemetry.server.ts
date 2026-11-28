import "server-only";

import type { Reporter } from "./telemetry";

export function ansimReporter(port: string | undefined, token: string | undefined): Reporter {
  const validPort = port && /^\d{1,5}$/.test(port) && Number(port) >= 1024 && Number(port) <= 65535;
  const target = validPort && token ? `http://127.0.0.1:${port}/events` : null;

  return (event) => {
    console.info(JSON.stringify({ event: "ansim.trace", ...event }));
    if (!target) return;
    void fetch(target, {
      method: "POST",
      headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
      body: JSON.stringify(event),
      signal: AbortSignal.timeout(1_000),
    }).catch(() => undefined);
  };
}
