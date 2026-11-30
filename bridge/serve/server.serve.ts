// Entry point of the bridge server (bridge/server.ts). The game needs pokerogue's test harness (jsdom,
// test/setup/*), so the server is one test that never ends. BRIDGE_PORT sets the port (default 7700).
// Launched by scripts/start_server.sh, which starts it again when it exits. A server error (the port in
// use, a client gone with a request running) fails the test, and vitest then exits.
//
// BRIDGE_MAX_RUNS (default 0: no limit): after that many runs the test ends, so the process exits and
// starts again with a fresh heap.

import Phaser from "phaser";
import { it } from "vitest";
import { serve } from "../server";
import { Session } from "../session";

const PORT = Number(process.env.BRIDGE_PORT ?? 7700);
const MAX_RUNS = Number(process.env.BRIDGE_MAX_RUNS || Number.POSITIVE_INFINITY);

it("serves the game", { timeout: 2 ** 31 - 1 }, async () => {
  const session = new Session(new Phaser.Game({ type: Phaser.HEADLESS }));
  const server = serve(PORT, session, MAX_RUNS);
  server.on("listening", () => process.stdout.write(`bridge listening on 127.0.0.1:${PORT}\n`));
  await new Promise<void>((resolve, reject) => {
    server.on("error", reject);
    server.on("maxRuns", resolve);
  });
  // Before vitest restores the mocks under the driver's hooks.
  session.close();
  process.stdout.write(`bridge on 127.0.0.1:${PORT} played ${MAX_RUNS} runs, exiting\n`);
});
