// A training session (issue #17): runs of the real game one at a time, played through the fixed-size
// encoding (bridge/encoding.ts) by an agent outside the process. bridge/server.ts serves one over TCP.
//
// The agent answers the decisions whose stage is in NETWORK_STAGES: battle moves, targets and switches
// (staged control 1, issue #22). greedyPolicy, the baseline (issue #14), answers the rest inside step(),
// so they never become env steps and their action slots stay masked. Each env step's reward is in
// bridge/reward.ts: waves cleared since the last step, plus the change in shaping potential.
//
// The harness resets the game between tests (vitest's restoreMocks, and the setup's afterEach clears
// PromptHandler's interval), but a server plays every run in one test, so close() does both itself,
// and also resets the spies, which vitest would otherwise keep with what they hold for the whole test.
// A new GameManager throws if the interval was not cleared. A test that plays a session must close() it
// before the test ends: the driver's hooks must come off before vitest restores the mocks under them.

import { GameManager } from "#test/framework/game-manager";
import { PromptHandler } from "#test/helpers/prompt-handler";
import type Phaser from "phaser";
import { vi } from "vitest";
import { type Decision, Driver } from "./driver";
import { actionMask, decodeAction, encodeObservation, N_ACTIONS } from "./encoding";
import type { Observation, StageObs } from "./observation";
import { greedyPolicy } from "./policy";
import { potential } from "./reward";
import { startClassicRun } from "./run";
import { randomTeam } from "./team";

/** Stages the agent answers; greedyPolicy answers the others. */
export const NETWORK_STAGES: ReadonlySet<StageObs["kind"]> = new Set(["command", "target", "switch", "checkSwitch"]);

/**
 * Sent to the env with every observation. Keys are snake_case for Python (SB3 reads `info` keys by name).
 * The run's result is set on its last step only.
 */
export interface StepInfo {
  /** The current wave, or the wave the run ended on. */
  wave: number;
  /** victory or defeat (terminated), or truncated (stopped by the driver: a stall, a turn cap, a crash). */
  outcome?: "victory" | "defeat" | "truncated";
  /** Waves cleared over the run, the real objective, apart from the shaped return. */
  waves_cleared?: number;
  /** Why the driver truncated the run. */
  reason?: string;
}

export interface StepResult {
  obs: number[];
  mask: boolean[];
  reward: number;
  terminated: boolean;
  truncated: boolean;
  info: StepInfo;
}

export class Session {
  private game: GameManager | null = null;
  private driver: Driver | null = null;
  /** The decision the agent is to answer, null once the run has ended. */
  private decision: Decision | null = null;
  /** The last encoded observation, sent again as the observation of the last step. */
  private vector: number[] = [];
  /** Waves cleared and shaping potential at the last decision the agent got. */
  private cleared = 0;
  private potential = 0;

  constructor(private readonly phaserGame: Phaser.Game) {}

  /** Start a run with the team and RNG of `seed`, and return its first decision for the agent. */
  async reset(seed: string): Promise<StepResult> {
    this.close();
    this.game = new GameManager(this.phaserGame);
    await startClassicRun(this.game, seed, ...randomTeam(seed));
    this.driver = new Driver(this.game);
    const obs = await this.advance();
    if (obs == null) {
      throw new Error(`Run ${seed} ended before its first battle decision`);
    }
    this.cleared = this.wave() - 1;
    this.potential = potential(obs);
    return this.result(obs, 0);
  }

  /** Answer the current decision with the action at `index`, and play on to the next one for the agent. */
  async step(index: number): Promise<StepResult> {
    if (this.driver == null || this.decision == null) {
      throw new Error("step called with no run in progress: reset first");
    }
    this.driver.act(decodeAction(index, this.decision.legal));
    const obs = await this.advance();
    if (obs != null) {
      const cleared = this.wave() - 1;
      const phi = potential(obs);
      const reward = cleared - this.cleared + phi - this.potential;
      this.cleared = cleared;
      this.potential = phi;
      return this.result(obs, reward);
    }
    return this.finish();
  }

  /** End the current run, if any, and undo what its GameManager set up. */
  close(): void {
    if (this.game == null) {
      return;
    }
    this.driver?.dispose();
    vi.restoreAllMocks();
    // vitest keeps every spy ever made, with its calls and implementation, and restoring doesn't drop
    // them. They hold each run's GameManager and the Pokémon in their call arguments: reset them all.
    vi.resetAllMocks();
    clearInterval(PromptHandler.runInterval);
    PromptHandler.runInterval = undefined;
    this.game = null;
    this.driver = null;
    this.decision = null;
  }

  /**
   * Play until a decision for the agent, answering the others with greedyPolicy. Returns its observation
   * and keeps the decision, or returns null and keeps the run's end (gameOver or truncated).
   */
  private async advance(): Promise<Observation | null> {
    const driver = this.driver!;
    for (;;) {
      const decision = await driver.next();
      this.decision = decision;
      if (decision.kind === "gameOver" || decision.kind === "truncated") {
        return null;
      }
      const obs = driver.observe();
      if (NETWORK_STAGES.has(obs.stage.kind)) {
        return obs;
      }
      driver.act(greedyPolicy(obs, decision.legal));
    }
  }

  private wave(): number {
    return this.game!.scene.currentBattle?.waveIndex ?? 0;
  }

  private result(obs: Observation, reward: number): StepResult {
    this.vector = encodeObservation(obs);
    const info = { wave: this.wave() };
    return { obs: this.vector, mask: actionMask(this.decision!.legal), reward, terminated: false, truncated: false, info };
  }

  /**
   * The last step of a run. A run that ends (won or lost) has potential 0, so its reward takes back the
   * last potential. A truncated run stopped in a state with no observation: its potential is left as it
   * was (no shaping), and SB3 bootstraps the return from the last observation, which is sent again.
   */
  private finish(): StepResult {
    const end = this.decision!;
    this.decision = null;
    const wave = this.wave();
    const mask = new Array<boolean>(N_ACTIONS).fill(false);
    if (end.kind === "truncated") {
      const cleared = Math.max(this.cleared, wave - 1);
      const info: StepInfo = { wave, outcome: "truncated", waves_cleared: cleared, reason: end.reason };
      return { obs: this.vector, mask, reward: cleared - this.cleared, terminated: false, truncated: true, info };
    }
    const victory = end.kind === "gameOver" && end.victory;
    const cleared = victory ? wave : wave - 1;
    const reward = cleared - this.cleared - this.potential;
    const info: StepInfo = { wave, outcome: victory ? "victory" : "defeat", waves_cleared: cleared };
    return { obs: this.vector, mask, reward, terminated: true, truncated: false, info };
  }
}
