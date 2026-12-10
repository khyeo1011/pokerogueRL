// Boots a Classic run of the real game (issue #3). The test harness changes the game to make tests
// deterministic. This undoes each change and seeds the game's own RNG per run instead.
//
// Where the harness changes the game, and how it is undone here:
//   - Max rolls for damage and every other battle roll: GameManager's constructor replaces
//     BattleScene.prototype.randBattleSeedInt. restoreRealGame() puts upstream's body back.
//   - No mystery encounters: GameManager.initDefaultOverrides() mocks the encounter rate to 0.
//     restoreRealGame() restores the mock.
//   - IVs of 31, Hardy natures, no shinies, no enemy starting items: applied by
//     classicMode.runToSummon(). startClassicRun() boots without it.
//   - Seed "test" on every run: set by generateStarters(). startClassicRun() sets the run's seed.
//   - Every Poké Ball catches: the mock tweens' addCounter() calls only onComplete, and a ball's shake
//     checks, the rolls that can fail, run in its counter's onRepeat (AttemptCapturePhase, and a mystery
//     encounter's catch in encounter-pokemon-utils.ts). restoreRealGame() makes the mock play the
//     repeats of those two counters, the only ones with a repeatDelay.
//   - Destroyed game objects stay in their containers. The scene's containers (the field, the field UI)
//     are mocks whose add() doesn't listen for the child's destroy event, as Phaser's Container does. So a
//     destroyed Pokémon stays on the field with no sprites: isOnField() is still true, and an animation
//     aimed at it throws. That happens after fleeing a double battle, when a trap's damage animation at
//     turn end targets an enemy the flee destroyed (`CommonBattleAnim.play`, "reading 'setPosition'").
//     It also keeps every destroyed Pokémon and battle info reachable from the scene, which the harness
//     reuses for every GameManager. restoreRealGame() makes the mock containers drop destroyed children,
//     including a MockSprite whose Phaser sprite is destroyed: MockSprite only wraps one, so it isn't a
//     Phaser object itself, and the field kept every destroyed one (~20 per wave played). The other mocks'
//     destroy() does nothing a container can hear, so each is wrapped to leave the containers it is in.
//   - Mock objects and sprites pile up: the mock texture manager keeps every object it creates in a list
//     nothing reads, and the Tera sparkle handler only forgets destroyed sprites on a tween repeat, which
//     the mock tweens never fire. Each mock sprite wraps a real Phaser sprite, which listens on the
//     global animation manager until destroyed, and the UI drops many without destroying them. That list
//     of listeners grew by ~1,000 per run, and every sprite destroyed searches it, so a process got slower
//     with each run until, after ~100 runs, a run took minutes. restoreRealGame() empties all three (the
//     listener only stops a sprite whose animation is removed from the manager, which never happens).
//     The same sprites wait in the scene's update list, which only the scene's update loop drains, and
//     that never runs here. Adding and removing a sprite searches the list, so restoreRealGame() empties
//     it too.
//   - More piles up per run: the party screen's icon animator keeps every icon it ever animated (nothing
//     calls its removeAll()), and a Phaser timer with no callback is never removed (Clock.update only
//     removes one that has dispatched, and only a callback dispatches). MockClock updates every timer
//     each millisecond. restoreRealGame() clears the icons and drops those timers.
//   - Each GameManager's ReloadHelper spies on its GameData, and vitest keeps every spy (with what it was
//     spying on) for the whole test. restoreRealGame() empties the last run's GameData, which only that
//     spy still holds, of its per-species tables.
//
// One upstream error is dropped instead of undone: resetSummonData() starts a Transform-reverting
// loadAssets() that nothing awaits, and leaveField(..., destroy) destroys the Pokémon right after (a
// transformed enemy recalled by The Expert Pokémon Breeder's onGameOver). When the load finishes,
// playAnim() finds no sprite and the promise rejects. A browser only logs that, but the driver ends the
// run on any unhandled rejection (issue #51, `tp100-324`). restoreRealGame() makes a load that finishes
// after its Pokémon was destroyed drop its error.
//
// One upstream crash is turned into the failure the game shows for every similar move. In a double
// battle, when the player's left Pokémon faints mid-turn and the right one is the last that can fight,
// ToggleDoublePositionPhase moves it to the left (battler index 1 to 0). Its MovePhase for the turn was
// queued before, so a move aimed at itself still targets index 1, now its fainted ally. Such a move
// normally fails ("But it failed!", no active target), but Destiny Bond's failAgainstFinalBossCondition
// reads the missing target first and throws (`night100-98394`, `night100-117133`). restoreRealGame()
// makes that condition pass when there is no target, so the move fails like the others.
//
// Two more upstream crashes are skipped, found by random-policy batches (issue #53):
//   - A ResetStatusPhase for a Pokémon already destroyed. Fleeing a double wild battle ends an enemy's
//     Neutralizing Gas (PreLeaveFieldAbAttr), so the other enemy's Insomnia cures its sleep, queueing a
//     ResetStatusPhase that runs after the flee destroyed it (EnemyPokemon.playSprite, "reading 'play'";
//     `rhunt100-35850`). The harness's tweens end at once, so the destroy may come sooner than in a
//     browser. restoreRealGame() makes the phase end without clearing the status of a destroyed Pokémon.
//   - A DamageAnimPhase with no Pokémon at its battler index. A Future Sight that lands after its user
//     switched out can hurt the user back off the field (Gulp Missile, Innards Out), and damageAndUpdate()
//     queues the animation at battler index -1 (DamageNumberHandler.add, "reading 'getBattlerIndex'";
//     `rhunt100-68195`, `rhunt100-138254`). The damage is already dealt, so restoreRealGame() makes the
//     phase end without its animation.
//
// And one upstream rule is kept that the game breaks: a party of at most six. The Expert Pokémon Breeder
// leaves only the chosen Pokémon in the party for its battle. If that's a Nincada and it evolves there,
// the Shedinja check sees a party of one and adds a Shedinja, and the party comes back with seven. The
// seventh can't be sent out (SwitchPhase only takes slots 0-5; on the party screen, cursor 6 is Cancel),
// so once it's the last that can fight, the battle goes on with no Pokémon to command (`rhunt100-117628`).
// restoreRealGame() makes the Shedinja check count the Pokémon the encounter holds aside.
//
// The game's own RNG is seeded from the run's seed. Some game code uses Math.random instead (trainer
// gender and evil-team doubles in getRandomTrainerFunc(), used on Classic waves 35, 62, 64 and 66), so
// startClassicRun() also replaces Math.random, for the rest of the test, with a generator seeded from
// the run's seed. With both, a run can be replayed from its seed and policy.
//
// The trainer and secret IDs are seeded too. GameData's constructor draws them from Math.random, and
// GameManager's constructor builds a new GameData before startClassicRun() can seed Math.random. They
// decide which Pokémon are shiny (Pokemon.trySetShiny), and shinies give luck, which upgrades rewards, so
// a run replayed with other IDs can go another way. startClassicRun() draws them from the run's seed,
// with their own generator so the game's streams are left as they were.

import { BattleScene } from "#app/battle-scene";
import { getGameMode } from "#app/game-mode";
import { globalScene } from "#app/global-scene";
import { activeOverrides } from "#app/overrides";
import { GameModes } from "#enums/game-modes";
import type { SpeciesId } from "#enums/species-id";
import { UiMode } from "#enums/ui-mode";
import { PlayerPokemon, Pokemon } from "#field/pokemon";
import type { MoveConditionFunc } from "#moves/move";
import { failAgainstFinalBossCondition } from "#moves/move-condition";
import { DamageAnimPhase } from "#phases/damage-anim-phase";
import { PokemonPhase } from "#phases/pokemon-phase";
import { ResetStatusPhase } from "#phases/reset-status-phase";
import { SelectStarterPhase } from "#phases/select-starter-phase";
import type { GameData } from "#system/game-data";
import type { GameManager } from "#test/framework/game-manager";
import { MockContainer } from "#test/mocks/mocks-container/mock-container";
import { MockSprite } from "#test/mocks/mocks-container/mock-sprite";
import { generateStarters } from "#test/utils/game-manager-utils";
import type { PhaseString } from "#types/phase-types";
import type { PokemonIconAnimHelper } from "#ui/pokemon-icon-anim-helper";
import Phaser from "phaser";
import { vi } from "vitest";

/** Marks MockContainer.prototype as patched by dropDestroyedChildren(), which happens once per process. */
const MOCK_ADD = Symbol("dropsDestroyedChildren");
/** Marks Pokemon.prototype as patched by dropLateLoadErrors(), once per process too. */
const LATE_LOAD = Symbol("dropsLateLoadErrors");
/** Marks failAgainstFinalBossCondition as patched by passWithoutTarget(), once per process too. */
const NO_TARGET = Symbol("passesWithoutTarget");
/** Marks ResetStatusPhase.prototype as patched by skipDestroyedReset(), once per process too. */
const DESTROYED_RESET = Symbol("skipsDestroyedReset");
/** Marks DamageAnimPhase.prototype as patched by skipOffFieldDamageAnim(), once per process too. */
const OFF_FIELD_ANIM = Symbol("skipsOffFieldDamageAnim");
/** Marks PlayerPokemon.prototype as patched by countHeldAsideParty(), once per process too. */
const HELD_ASIDE = Symbol("countsHeldAsideParty");
/** Marks a GameManager's mock tweens as patched by playShakeChecks(): each GameManager has its own. */
const SHAKE_CHECKS = Symbol("playsShakeChecks");

/** The GameData of the last run, emptied once the next run has its own. */
let lastGameData: GameData | null = null;

/** Undo the game changes made by GameManager's constructor. Call after each `new GameManager()`. */
export function restoreRealGame(): void {
  // Upstream's body (src/battle-scene.ts). The original can't be saved at import instead: vitest runs
  // with isolate: false, so a GameManager from an earlier test file may already have replaced it.
  BattleScene.prototype.randBattleSeedInt = function (
    this: BattleScene,
    range: number,
    min = 0,
  ) {
    return this.currentBattle?.randSeedInt(range, min);
  };
  vi.spyOn(
    activeOverrides,
    "MYSTERY_ENCOUNTER_RATE_OVERRIDE",
    "get",
  ).mockRestore();
  (globalScene.textures as unknown as { list: unknown[] }).list.length = 0;
  globalScene["spriteTeraSparkleHandler"].removeAll();
  globalScene.anims.removeAllListeners(Phaser.Animations.Events.REMOVE_ANIMATION);
  const updateList = globalScene.sys.updateList as unknown as {
    _pending: unknown[];
    _active: unknown[];
    _destroy: unknown[];
    _toProcess: number;
  };
  updateList._pending.length = 0;
  updateList._active.length = 0;
  updateList._destroy.length = 0;
  updateList._toProcess = 0;
  for (const handler of globalScene.ui.handlers) {
    (handler as { iconAnimHandler?: PokemonIconAnimHelper })["iconAnimHandler"]?.removeAll();
  }
  const clock = globalScene.time as unknown as { _active: Phaser.Time.TimerEvent[] };
  clock._active = clock._active.filter(event => event.callback != null);
  if (lastGameData != null && lastGameData !== globalScene.gameData) {
    Object.assign(lastGameData, { dexData: {}, defaultDexData: null, starterData: {} });
  }
  lastGameData = globalScene.gameData;
  if (!(MOCK_ADD in MockContainer.prototype)) {
    dropDestroyedChildren();
  }
  if (!(LATE_LOAD in Pokemon.prototype)) {
    dropLateLoadErrors();
  }
  if (!(NO_TARGET in failAgainstFinalBossCondition)) {
    passWithoutTarget();
  }
  if (!(DESTROYED_RESET in ResetStatusPhase.prototype)) {
    skipDestroyedReset();
  }
  if (!(OFF_FIELD_ANIM in DamageAnimPhase.prototype)) {
    skipOffFieldDamageAnim();
  }
  if (!(HELD_ASIDE in PlayerPokemon.prototype)) {
    countHeldAsideParty();
  }
  if (!(SHAKE_CHECKS in globalScene.tweens)) {
    playShakeChecks();
  }
}

/** The parts of a counter tween's config that playShakeChecks() reads. */
interface CounterConfig {
  repeat?: number;
  repeatDelay?: number;
  onRepeat?: () => void;
  onComplete?: () => void;
}

/**
 * Make the mock tweens play a Poké Ball's shake counter as Phaser would: `repeat` calls of onRepeat, then
 * onComplete, unless one of them called stop(). Only counters with a repeatDelay (the two shake counters)
 * change; the rest keep the mock's onComplete alone, which skips e.g. every battle animation's frames. The
 * calls start in a microtask: onRepeat stops the counter that addCounter() returns, which the caller
 * hasn't assigned yet. The checks roll the battle's seeded RNG, so a run still replays from its seed.
 */
function playShakeChecks(): void {
  const tweens = globalScene.tweens as unknown as {
    addCounter: (config: CounterConfig) => unknown;
    [SHAKE_CHECKS]?: true;
  };
  const { addCounter } = tweens;
  tweens.addCounter = config => {
    const { repeat, repeatDelay, onRepeat, onComplete } = config;
    if (repeatDelay === undefined || repeat === undefined || repeat < 0 || onRepeat == null) {
      return addCounter(config);
    }
    let stopped = false;
    queueMicrotask(() => {
      for (let i = 0; i < repeat && !stopped; i++) {
        onRepeat();
      }
      if (!stopped) {
        onComplete?.();
      }
    });
    return {
      stop: () => {
        stopped = true;
      },
    };
  };
  tweens[SHAKE_CHECKS] = true;
}

/** Make MockContainer remove a (real Phaser or MockSprite) child when the child is destroyed, like Container.addHandler. */
function dropDestroyedChildren(): void {
  const proto = MockContainer.prototype as MockContainer & { [MOCK_ADD]?: true };
  const { add, addAt } = proto;
  const listen = (container: MockContainer, obj: unknown) => {
    for (const child of Array.isArray(obj) ? obj : [obj]) {
      // A MockSprite's destroy() destroys the Phaser sprite it wraps.
      const target = child instanceof MockSprite ? child["phaserSprite"] : child;
      if (target instanceof Phaser.GameObjects.GameObject) {
        target.once(Phaser.GameObjects.Events.DESTROY, () => container.remove(child as any));
      } else if (typeof child?.destroy === "function") {
        (child[PARENTS] ?? leaveParentsOnDestroy(child)).add(container);
      }
    }
  };
  proto.add = function (this: MockContainer, obj) {
    listen(this, obj);
    return add.call(this, obj);
  };
  proto.addAt = function (this: MockContainer, obj, index) {
    listen(this, obj);
    return addAt.call(this, obj, index);
  };
  proto[MOCK_ADD] = true;
}

/** The containers a mock object is in. */
const PARENTS = Symbol("parents");

/** Make a mock object's destroy() remove it from the containers it is in. Returns that set of containers. */
function leaveParentsOnDestroy(child: { destroy: (...args: unknown[]) => unknown; [PARENTS]?: Set<MockContainer> }) {
  const parents = new Set<MockContainer>();
  const { destroy } = child;
  child[PARENTS] = parents;
  child.destroy = function (this: typeof child, ...args) {
    for (const container of parents) {
      container.remove(this as any);
    }
    parents.clear();
    return destroy.apply(this, args);
  };
  return parents;
}

/** Make Pokemon.loadAssets drop its error if the Pokémon was destroyed (scene unset) before the load finished. */
function dropLateLoadErrors(): void {
  const proto = Pokemon.prototype as Pokemon & { [LATE_LOAD]?: true };
  const { loadAssets } = proto;
  proto.loadAssets = function (this: Pokemon, ...args) {
    return loadAssets.apply(this, args).catch((error: unknown) => {
      if (this.scene != null) {
        throw error;
      }
    });
  };
  proto[LATE_LOAD] = true;
}

/** Make Destiny Bond's final-boss condition pass when the move has no target, instead of throwing. */
function passWithoutTarget(): void {
  const condition = failAgainstFinalBossCondition as { func: MoveConditionFunc; [NO_TARGET]?: true };
  const { func } = condition;
  condition.func = (user, target, move) => target == null || func(user, target, move);
  condition[NO_TARGET] = true;
}

/** Make ResetStatusPhase end without clearing the status of a Pokémon destroyed (scene unset) since it was queued. */
function skipDestroyedReset(): void {
  const proto = ResetStatusPhase.prototype as ResetStatusPhase & { [DESTROYED_RESET]?: true };
  const { start } = proto;
  proto.start = function (this: ResetStatusPhase) {
    if (this["pokemon"].scene == null) {
      this.end();
      return;
    }
    start.call(this);
  };
  proto[DESTROYED_RESET] = true;
}

/**
 * Make DamageAnimPhase end without its animation when no Pokémon is at its battler index. It ends as a
 * PokemonPhase: its own end() would start the final boss's second phase for the missing Pokémon.
 */
function skipOffFieldDamageAnim(): void {
  const proto = DamageAnimPhase.prototype as DamageAnimPhase & { [OFF_FIELD_ANIM]?: true };
  const { start } = proto;
  proto.start = function (this: DamageAnimPhase) {
    if (this.getPokemon() == null) {
      PokemonPhase.prototype.end.call(this);
      return;
    }
    start.call(this);
  };
  proto[OFF_FIELD_ANIM] = true;
}

/**
 * Make a Nincada's evolution add no Shedinja when the party and the Pokémon The Expert Pokémon Breeder holds
 * aside (encounter.misc.originalParty) already make six.
 */
function countHeldAsideParty(): void {
  const proto = PlayerPokemon.prototype as unknown as {
    handleSpecialEvolutions: (...args: unknown[]) => void;
    [HELD_ASIDE]?: true;
  };
  const { handleSpecialEvolutions } = proto;
  proto.handleSpecialEvolutions = function (this: PlayerPokemon, ...args) {
    const heldAside: Pokemon[] = globalScene.currentBattle?.mysteryEncounter?.misc?.originalParty ?? [];
    if (new Set([...globalScene.getPlayerParty(), ...heldAside]).size >= 6) {
      return;
    }
    handleSpecialEvolutions.apply(this, args);
  };
  proto[HELD_ASIDE] = true;
}

/** Replace Math.random with a generator seeded from `seed` until the test ends (vitest's restoreMocks). */
export function seedMathRandom(seed: string): void {
  const rng = new Phaser.Math.RandomDataGenerator([`math:${seed}`]);
  vi.spyOn(Math, "random").mockImplementation(() => rng.frac());
}

/**
 * Boot a Classic run of the real game with `speciesIds` as starters and its RNG (and Math.random) seeded
 * from `seed`. Stops after wave 1's EncounterPhase ends, like `classicMode.runToSummon()`, so a Driver
 * can take over. It runs the boot's phases itself instead of through the harness's PhaseInterceptor,
 * which polls every 50 ms for a phase to end: that was ~100 of a boot's ~107 ms.
 */
export async function startClassicRun(
  game: GameManager,
  seed: string,
  ...speciesIds: SpeciesId[]
): Promise<void> {
  restoreRealGame();
  seedMathRandom(seed);
  // Skip LoginPhase without starting it, as game.runToTitle() does.
  expectPhase(game, "LoginPhase");
  game.scene.phaseManager.shiftPhase();

  await runPhase(game, "TitlePhase", UiMode.TITLE, () => {
    const scene = game.scene;
    scene.gameMode = getGameMode(GameModes.CLASSIC);
    const ids = new Phaser.Math.RandomDataGenerator([`ids:${seed}`]);
    scene.gameData.trainerId = ids.integerInRange(0, 65535);
    scene.gameData.secretId = ids.integerInRange(0, 65535);
    scene.setSeed(seed);
    scene.resetSeed();
    const starters = generateStarters(scene, speciesIds);
    scene.setSeed(seed);
    scene.phaseManager.pushNew("EncounterPhase", false);
    new SelectStarterPhase().initBattle(starters);
  });
  await runPhase(game, "EncounterPhase");
  // generateStarters() skips the starter-select UI, which is what normally fills player movesets.
  for (const pokemon of game.scene.getPlayerParty()) {
    pokemon.generateAndPopulateMoveset();
  }
}

/** Throw unless the current phase is `name`: the boot below assumes the game's phase order. */
function expectPhase(game: GameManager, name: PhaseString): void {
  const current = game.scene.phaseManager.getCurrentPhase();
  if (!current.is(name)) {
    throw new Error(`startClassicRun expected ${name}, but the current phase is ${current.phaseName}`);
  }
}

/**
 * Start the current phase, which must be `name`, and resolve when it ends. If `mode` is given, call
 * `onMode` once that UI mode is shown, as the harness's PromptHandler would.
 */
async function runPhase(
  game: GameManager,
  name: PhaseString,
  mode?: UiMode,
  onMode?: () => void,
): Promise<void> {
  expectPhase(game, name);
  const pm = game.scene.phaseManager;
  const ui = game.scene.ui as unknown as {
    setModeInternal: (mode: UiMode, ...rest: any[]) => Promise<void>;
  };
  const startCurrentPhase = pm["startCurrentPhase"];
  const setModeInternal = ui.setModeInternal;
  try {
    await new Promise<void>((resolve, reject) => {
      // A phase's end calls this. The PhaseInterceptor's version only marks it idle, for its next poll.
      pm["startCurrentPhase"] = resolve;
      ui.setModeInternal = (m, ...rest) => {
        const done = setModeInternal.call(ui, m, ...rest);
        if (m === mode) {
          ui.setModeInternal = setModeInternal;
          done.then(onMode).catch(reject);
        }
        return done;
      };
      Promise.resolve(pm.getCurrentPhase().start()).catch(reject);
    });
  } finally {
    pm["startCurrentPhase"] = startCurrentPhase;
    ui.setModeInternal = setModeInternal;
  }
}
