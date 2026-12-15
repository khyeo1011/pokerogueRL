// Headless PokéRogue bridge: one game per process, served over TCP to one env (src/pokerogue_rl/env.py).
//
// Protocol: newline-delimited JSON, one request -> one response, answered in order.
//   {"cmd": "reset", "seed": string} -> {"obs": number[], "mask": bool[], "info": {...}}
//   {"cmd": "step", "action": int}   -> {"obs": number[], "mask": bool[], "reward": number,
//                                        "terminated": bool, "truncated": bool, "info": {...}}
//   {"cmd": "restart"}               -> {"restarting": true}, then the server stops (see serve())
//   anything that fails               -> {"error": string}
// `mask` marks the legal actions (all false on a run's last step); `info` is a StepInfo (bridge/session.ts).
// The seed fixes the starter team and the game's RNG: training uses "train-<n>", never "eval-<n>".
//
// The game needs pokerogue's test harness, so the server runs inside vitest: bridge/serve/server.serve.ts
// is its entry point, launched by scripts/start_server.sh.

import { createServer, type Server, type Socket } from "node:net";
import type { Session, StepResult } from "./session";

// Must match OBS_DIM / N_ACTIONS in bridge/encoding.ts (bridge/test/encoding.test.ts checks) and
// src/pokerogue_rl/env.py (tests/test_constants.py checks).
const OBS_DIM = 2670;
const N_ACTIONS = 272;

async function handle(session: Session, msg: { cmd?: unknown; seed?: unknown; action?: unknown }): Promise<object> {
  switch (msg.cmd) {
    case "reset":
      if (typeof msg.seed !== "string") {
        return { error: `reset needs a string seed, got ${JSON.stringify(msg.seed)}` };
      }
      return checked(await session.reset(msg.seed));
    case "step": {
      const { action } = msg;
      if (!(typeof action === "number" && Number.isInteger(action) && action >= 0 && action < N_ACTIONS)) {
        return { error: `action out of range: ${JSON.stringify(action)}` };
      }
      return checked(await session.step(action));
    }
    case "restart":
      return { restarting: true };
    default:
      return { error: `unknown cmd: ${JSON.stringify(msg.cmd)}` };
  }
}

/** `result`, after checking it has the sizes the env expects. */
function checked<T extends { obs: number[]; mask: boolean[] }>(result: T): T {
  if (result.obs.length !== OBS_DIM || result.mask.length !== N_ACTIONS) {
    throw new Error(`Sizes ${result.obs.length}/${result.mask.length}, expected ${OBS_DIM}/${N_ACTIONS}`);
  }
  return result;
}

/**
 * Serve `session` on 127.0.0.1:`port` (0: any free port), one request at a time, to one client at a time.
 * A second client is answered an error and closed: its requests would interleave with the first's on the one
 * session, and a step of one would land on a run the other ended ("step called with no run in progress").
 *
 * A client that disconnects before its answer (the env gave up on a step that hung) leaves the session
 * busy in a state no one will answer for, and a new client would interleave with it. The server then
 * emits an error, so the process ends and scripts/start_server.sh starts a fresh one.
 *
 * After answering a restart, or the last step of run `maxRuns`, the server stops: it closes the connection
 * and the listening socket, answers nothing more and emits "stop", so the process can end and start again
 * with a fresh heap (it grows by ~0.3 MB per run). The env reconnects once the new process listens.
 */
export function serve(port: number, session: Session, maxRuns = Number.POSITIVE_INFINITY): Server {
  let runs = 0;
  let stopped = false;
  let client: Socket | null = null;
  const server = createServer(socket => {
    if (client != null) {
      socket.end(`${JSON.stringify({ error: "another client is connected to this bridge" })}\n`);
      return;
    }
    client = socket;
    let buffer = "";
    // Requests run one after another, even if the client sends the next before the answer.
    let queue = Promise.resolve();
    let pending = 0;

    socket.setEncoding("utf8");
    socket.on("close", () => {
      client = null;
      if (pending > 0 && !stopped) {
        server.emit("error", new Error("Client disconnected while a request was running"));
      }
    });
    socket.on("data", chunk => {
      buffer += chunk;
      let nl: number;
      while ((nl = buffer.indexOf("\n")) >= 0) {
        const line = buffer.slice(0, nl);
        buffer = buffer.slice(nl + 1);
        pending++;
        queue = queue.then(async () => {
          if (stopped) {
            pending--;
            return;
          }
          let response: object;
          try {
            response = await handle(session, JSON.parse(line));
          } catch (error) {
            response = { error: error instanceof Error ? `${error.name}: ${error.message}` : String(error) };
          }
          pending--;
          if (!socket.destroyed) {
            socket.write(`${JSON.stringify(response)}\n`);
          }
          const { terminated, truncated } = response as Partial<StepResult>;
          if ("restarting" in response || ((terminated || truncated) && ++runs >= maxRuns)) {
            stopped = true;
            socket.end();
            server.close();
            server.emit("stop");
          }
        });
      }
    });
    socket.on("error", () => socket.destroy());
  });
  server.listen(port, "127.0.0.1");
  return server;
}
