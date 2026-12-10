// Checks the training session and its server (issue #17) and the reward (issue #18): the agent only sees
// battle decisions, a run's return is the waves it cleared (the shaping cancels out), runs replay from
// their seed when several are played in one process, and the TCP protocol answers in order.
// Run with scripts/test_bridge.sh session.

import { connect } from "node:net";
import type { AddressInfo } from "node:net";
import { globalScene } from "#app/global-scene";
import { MockSprite } from "#test/mocks/mocks-container/mock-sprite";
import Phaser from "phaser";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { N_ACTIONS, OBS_DIM, STAGE_KINDS } from "../encoding";
import { potential, SHAPING } from "../reward";
import { serve } from "../server";
import { NETWORK_STAGES, Session, type StepResult } from "../session";
import { obs, snorlax, user } from "./built-observations";

describe("potential", () => {
  it("is 0 with both sides at full HP", () => {
    expect(potential({ ...obs({ enemies: [snorlax({ hp: 1 })] }), party: [user()] })).toBe(0);
  });

  it("rises as enemies lose HP and falls as the party does", () => {
    const party = [user({ hp: 100 }), user({ hp: 50 })];
    const o = { ...obs({ enemies: [snorlax({ hp: 0.5 }), snorlax({ hp: 0 })] }), party };
    expect(potential(o)).toBeCloseTo(SHAPING * (150 / 200 - 0.25));
  });

  it("counts no enemy term with no enemy on the field", () => {
    expect(potential({ ...obs(), party: [user({ hp: 25 })] })).toBeCloseTo(SHAPING * 0.25);
  });
});

/** The stage kind of an encoded observation, from its stage one-hot. */
const stageOf = (vector: number[]) => STAGE_KINDS[vector.slice(0, STAGE_KINDS.length).indexOf(1)];

describe("session", () => {
  let session: Session;
  /** Per seed: the rewards and observations of one run, joined. */
  const traces = new Map<string, string[]>();

  beforeAll(() => {
    session = new Session(new Phaser.Game({ type: Phaser.HEADLESS }));
  });

  // Within the test: vitest restores mocks after it, and the driver's hooks must come off first.
  afterEach(() => session.close());

  /** Play a run on random unmasked indices, as MaskablePPO would, checking each step. */
  async function play(seed: string): Promise<{ last: StepResult; total: number; trace: string[] }> {
    let state = [...seed].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);
    let result = await session.reset(seed);
    const trace: string[] = [];
    let total = 0;
    for (let n = 0; n < 5000; n++) {
      expect(result.obs).toHaveLength(OBS_DIM);
      expect(NETWORK_STAGES.has(stageOf(result.obs))).toBe(true);
      trace.push(`${result.reward}|${result.obs.join()}`);
      const allowed = result.mask.flatMap((legal, i) => (legal ? [i] : []));
      state = (state * 1664525 + 1013904223) >>> 0;
      result = await session.step(allowed[state % allowed.length]);
      total += result.reward;
      if (result.terminated || result.truncated) {
        return { last: result, total, trace };
      }
    }
    throw new Error(`Run ${seed} did not end in 5000 steps`);
  }

  it.each(["srv-a", "srv-b", "srv-a"])("plays %s with the agent on battle decisions", { timeout: 300_000 }, async seed => {
    const { last, total, trace } = await play(seed);
    expect(last.terminated).toBe(true);
    expect(last.info.outcome).toBe("defeat");
    expect(last.info.waves_cleared).toBe(last.info.wave - 1);
    expect(total).toBeCloseTo(last.info.waves_cleared!, 9);
    expect(last.mask).toEqual(new Array(N_ACTIONS).fill(false));
    await expect(session.step(0)).rejects.toThrow("no run in progress");
    if (traces.has(seed)) {
      expect(trace).toEqual(traces.get(seed));
    }
    traces.set(seed, trace);
  });

  // Each of these grew with every wave a process played, and slowed it down (searching the lists).
  it("leaves no sprites, timers, spy calls or game data of a run behind", { timeout: 300_000 }, async () => {
    // Earlier test files in this worker may have left destroyed sprites on the field: their tests boot
    // through the harness, before restoreRealGame() first makes the field drop them.
    const onField = new Set(globalScene.field.list);
    await play("srv-a");
    const scene = globalScene;
    const updateList = scene.sys.updateList as unknown as { _pending: unknown[] };
    const pending = [...updateList._pending];
    const activeTimers = () => (scene.time as unknown as { _active: Phaser.Time.TimerEvent[] })._active;
    const idleTimers = activeTimers().filter(timer => timer.callback == null);
    const icons = scene.ui.handlers.flatMap(h => [...(h["iconAnimHandler"]?.["icons"].keys() ?? [])]);
    const gameData = scene.gameData;
    // One of the GameManager's spies. Their calls and implementations hold the run's Pokémon and GameManager.
    const spy = vi.spyOn(scene.ui, "shouldSkipDialogue");
    scene.ui.shouldSkipDialogue("dialogue");
    expect([pending.length, idleTimers.length, icons.length, spy.mock.calls.length]).not.toContain(0);
    const destroyed = scene.field.list.filter(
      c => !onField.has(c) && c instanceof MockSprite && c["phaserSprite"].scene == null,
    );
    expect(destroyed).toEqual([]);
    const text = scene.add.text(0, 0, "x");
    scene.fieldUI.add(text);
    text.destroy();
    expect(scene.fieldUI.list).not.toContain(text);

    session.close();
    expect(spy.mock.calls).toEqual([]);
    await session.reset("srv-b");
    expect(updateList._pending.filter(sprite => pending.includes(sprite))).toEqual([]);
    expect(idleTimers.filter(timer => activeTimers().includes(timer))).toEqual([]);
    const iconsNow = scene.ui.handlers.flatMap(h => [...(h["iconAnimHandler"]?.["icons"].keys() ?? [])]);
    expect(iconsNow.filter(icon => icons.includes(icon))).toEqual([]);
    expect(gameData.dexData).toEqual({});
  });
});

describe("server", () => {
  it("answers requests in order, and errors without stopping", { timeout: 120_000 }, async () => {
    const session = new Session(new Phaser.Game({ type: Phaser.HEADLESS }));
    const server = serve(0, session);
    await new Promise(resolve => server.once("listening", resolve));
    const socket = connect((server.address() as AddressInfo).port, "127.0.0.1");
    socket.setEncoding("utf8");
    const lines: string[] = [];
    let buffer = "";
    let waiting: (() => void) | null = null;
    socket.on("data", chunk => {
      buffer += chunk;
      let nl: number;
      while ((nl = buffer.indexOf("\n")) >= 0) {
        lines.push(buffer.slice(0, nl));
        buffer = buffer.slice(nl + 1);
      }
      waiting?.();
    });
    /** Send `requests` at once, and return the next `requests.length` responses. */
    const send = async (...requests: object[]) => {
      const start = lines.length;
      socket.write(requests.map(r => `${JSON.stringify(r)}\n`).join(""));
      while (lines.length < start + requests.length) {
        await new Promise<void>(resolve => {
          waiting = resolve;
        });
      }
      return lines.slice(start, start + requests.length).map(line => JSON.parse(line));
    };

    try {
      const [noRun, badSeed, unknown] = await send(
        { cmd: "step", action: 0 },
        { cmd: "reset", seed: 7 },
        { cmd: "jump" },
      );
      expect(noRun.error).toMatch("no run in progress");
      expect(badSeed.error).toMatch("string seed");
      expect(unknown.error).toMatch("unknown cmd");

      const [reset] = await send({ cmd: "reset", seed: "srv-tcp" });
      expect(reset.obs).toHaveLength(OBS_DIM);
      expect(reset.info.wave).toBe(1);
      const legal = (reset.mask as boolean[]).indexOf(true);
      const illegal = (reset.mask as boolean[]).indexOf(false);
      const [outOfRange, masked, step] = await send(
        { cmd: "step", action: N_ACTIONS },
        { cmd: "step", action: illegal },
        { cmd: "step", action: legal },
      );
      expect(outOfRange.error).toMatch("out of range");
      expect(masked.error).toBeDefined();
      expect(step.obs).toHaveLength(OBS_DIM);
      expect(typeof step.reward).toBe("number");
    } finally {
      socket.destroy();
      server.close();
      session.close();
    }
  });

  it("errors when a client leaves before its answer, so the process restarts", async () => {
    // A reset that runs until the test lets it finish, like a step that hangs.
    let finish = () => {};
    const session = { reset: () => new Promise(resolve => (finish = () => resolve({ obs: [], mask: [] }))) };
    const server = serve(0, session as unknown as Session);
    await new Promise(resolve => server.once("listening", resolve));
    const port = (server.address() as AddressInfo).port;
    const errored = new Promise<Error>(resolve => server.once("error", resolve));
    const leave = (request?: object) =>
      new Promise<void>(resolve => {
        const socket = connect(port, "127.0.0.1", () => {
          if (request != null) {
            socket.write(`${JSON.stringify(request)}\n`);
          }
          // Give the server time to read the request before the client leaves.
          setTimeout(() => socket.destroy(), 50);
        });
        socket.on("close", () => resolve());
      });
    const within = (ms: number) => new Promise(resolve => setTimeout(() => resolve("none"), ms));

    try {
      await leave();
      expect(await Promise.race([errored, within(200)])).toBe("none");
      await leave({ cmd: "reset", seed: "hang" });
      expect(await Promise.race([errored, within(2000)])).toMatchObject({ message: /while a request was running/ });
    } finally {
      finish();
      server.close();
    }
  });

  it("refuses a second client while one is connected", async () => {
    // Two clients on one session interleave their runs: a step of one lands on a run the other ended.
    const result = { obs: new Array(OBS_DIM).fill(0), mask: new Array(N_ACTIONS).fill(false), info: { wave: 1 } };
    const server = serve(0, { reset: async () => result } as unknown as Session);
    await new Promise(resolve => server.once("listening", resolve));
    const port = (server.address() as AddressInfo).port;
    const open = async () => {
      const socket = connect(port, "127.0.0.1");
      await new Promise(resolve => socket.once("connect", resolve));
      socket.setEncoding("utf8");
      const lines: string[] = [];
      let buffer = "";
      socket.on("data", chunk => {
        buffer += chunk;
        lines.push(...buffer.split("\n").slice(0, -1));
        buffer = buffer.slice(buffer.lastIndexOf("\n") + 1);
      });
      const closed = new Promise(resolve => socket.once("close", resolve));
      const answer = async (request: object) => {
        const n = lines.length;
        socket.write(`${JSON.stringify(request)}\n`);
        await vi.waitFor(() => expect(lines.length).toBeGreaterThan(n));
        return JSON.parse(lines[n]);
      };
      return { socket, lines, closed, answer };
    };

    try {
      const first = await open();
      expect(await first.answer({ cmd: "reset", seed: "a" })).toMatchObject({ info: { wave: 1 } });
      const second = await open();
      await second.closed;
      expect(second.lines.map(line => JSON.parse(line))).toEqual([{ error: expect.stringMatching(/another client/) }]);
      // The first client is still served.
      expect(await first.answer({ cmd: "reset", seed: "b" })).toMatchObject({ info: { wave: 1 } });
      // Once it leaves, the next client (the env reconnecting) is served.
      first.socket.destroy();
      await first.closed;
      const third = await open();
      expect(await third.answer({ cmd: "reset", seed: "c" })).toMatchObject({ info: { wave: 1 } });
      third.socket.destroy();
    } finally {
      server.close();
    }
  });

  it("stops after maxRuns runs, answering nothing more", async () => {
    // Every step ends the run.
    let resets = 0;
    const result = { obs: new Array(OBS_DIM).fill(0), mask: new Array(N_ACTIONS).fill(false), info: { wave: 1 } };
    const session = {
      reset: async () => {
        resets++;
        return result;
      },
      step: async () => ({ ...result, reward: 0, terminated: true, truncated: false }),
    };
    const server = serve(0, session as unknown as Session, 2);
    await new Promise(resolve => server.once("listening", resolve));
    const stopped = new Promise(resolve => server.once("stop", resolve));
    const errored = new Promise(resolve => server.once("error", resolve));
    const socket = connect((server.address() as AddressInfo).port, "127.0.0.1");
    const closed = new Promise(resolve => socket.on("close", resolve));
    let answers = 0;
    socket.setEncoding("utf8");
    socket.on("data", chunk => (answers += chunk.split("\n").length - 1));
    const run = `${JSON.stringify({ cmd: "reset", seed: "x" })}\n${JSON.stringify({ cmd: "step", action: 0 })}\n`;

    socket.write(run + run + run);
    await stopped;
    await closed;
    expect(answers).toBe(4);
    expect(resets).toBe(2);
    expect(server.listening).toBe(false);
    expect(await Promise.race([errored, new Promise(resolve => setTimeout(() => resolve("none"), 200))])).toBe("none");
  });

  it("stops after answering a restart", async () => {
    const server = serve(0, {} as Session);
    await new Promise(resolve => server.once("listening", resolve));
    const stopped = new Promise(resolve => server.once("stop", resolve));
    const socket = connect((server.address() as AddressInfo).port, "127.0.0.1");
    let received = "";
    socket.setEncoding("utf8");
    socket.on("data", chunk => (received += chunk));
    const closed = new Promise(resolve => socket.on("close", resolve));

    socket.write(`${JSON.stringify({ cmd: "restart" })}\n${JSON.stringify({ cmd: "jump" })}\n`);
    await stopped;
    await closed;
    expect(received).toBe(`${JSON.stringify({ restarting: true })}\n`);
    expect(server.listening).toBe(false);
  });
});
