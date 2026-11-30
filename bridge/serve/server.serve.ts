// Entry point of the bridge server (bridge/server.ts). The game needs pokerogue's test harness (jsdom,
// test/setup/*), so the server is one test that never ends. BRIDGE_PORT sets the port (default 7700).
// Launched by scripts/start_server.sh, which starts it again when it exits. A server error (the port in
// use, a client gone with a request running) fails the test, and vitest then exits.

import Phaser from "phaser";
import { it } from "vitest";
import { serve } from "../server";
import { Session } from "../session";

const PORT = Number(process.env.BRIDGE_PORT ?? 7700);

it("serves the game", { timeout: 2 ** 31 - 1 }, async () => {
  const session = new Session(new Phaser.Game({ type: Phaser.HEADLESS }));
  const server = serve(PORT, session);
  server.on("listening", () => process.stdout.write(`bridge listening on 127.0.0.1:${PORT}\n`));
  await new Promise<never>((_, reject) => server.on("error", reject));
});
