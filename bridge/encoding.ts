// Fixed-size encoding for MaskablePPO (issue #16): the observation (bridge/observation.ts) as a vector of
// OBS_DIM numbers, and every action of every decision (bridge/decisions.ts) as an index in [0, N_ACTIONS).
// It reads only the Observation and the legal actions, so it knows no more than the policy may.
//
// Observation vector, in order: a one-hot of the stage, the stage-specific part, the run, the six party
// slots, then the battle. Every part has a fixed width: lists fill fixed slots and are padded with zeros.
//
// Conventions:
// - ID slots hold `id + 1`, and 0 for none or unknown (a padded slot, an unrevealed move). The network
//   embeds them by vocabulary (#17): each slot names its vocabulary (vocabSizes()), and obsSpec() lists the slots
//   of each, which bridge/test/encoding.test.ts writes to src/pokerogue_rl/obs_spec.json for Python.
//   Item keys are numbered by their sorted order in `modifierTypes`.
// - Values that may be unknown (enemy moves and ability) get a flag saying whether they are known, next to
//   a neutral value, so "unknown" never looks like a real value.
// - Other numbers are scaled to roughly [0, 1].
//
// Action space: one block of slots per action kind (ACTION_BLOCKS), the same at every stage, so stages
// handed to the network later (#22-#26) use slots that are already there. The mask allows exactly the
// legal actions; a legal action past a cap (e.g. a 9th reward option) has no slot and is left out.

import { speciesDataRegistry } from "#app/global-species-data-registry";
import { allMoves, modifierTypes } from "#data/data-lists";
import { AbilityId } from "#enums/ability-id";
import { ArenaTagType } from "#enums/arena-tag-type";
import { BiomeId } from "#enums/biome-id";
import { MoveId } from "#enums/move-id";
import { MysteryEncounterTier } from "#enums/mystery-encounter-tier";
import { MysteryEncounterType } from "#enums/mystery-encounter-type";
import { Nature } from "#enums/nature";
import { PokeballType } from "#enums/pokeball";
import { PokemonType } from "#enums/pokemon-type";
import { SpeciesId } from "#enums/species-id";
import { TrainerType } from "#enums/trainer-type";
import type { Action } from "./decisions";
import {
  type BattleObs,
  type EnemyPokemonObs,
  type FieldEffectObs,
  type FieldObs,
  type ItemObs,
  type Observation,
  type OwnPokemonObs,
  type RewardOptionObs,
  type RunObs,
  type StageObs,
  VISIBLE_BATTLER_TAGS,
} from "./observation";

// #region sizes

export const MAX_PARTY = 6;
export const MAX_MOVES = 4;
/** Field slots per side. */
export const MAX_FIELD = 2;
/** Reward options: 3, more with Golden Poké Balls. */
export const MAX_REWARDS = 8;
/** The full shop row (getPlayerShopModifierTypeOptionsForWave). */
export const MAX_SHOP = 14;
/** Memory Mushroom: moves to relearn, per Pokémon. */
export const MAX_RELEARN_MOVES = 16;
export const MAX_ME_OPTIONS = 8;
export const MAX_ME_SUB_OPTIONS = 16;
export const MAX_RUN_MODIFIERS = 32;
export const MAX_ENEMY_MODIFIERS = 16;
export const MAX_HELD_ITEMS = 12;
export const MAX_ARENA_TAGS = 8;

/** Balls the command menu can throw, in PokeballType order. */
export const BALLS = [
  PokeballType.POKEBALL,
  PokeballType.GREAT_BALL,
  PokeballType.ULTRA_BALL,
  PokeballType.ROGUE_BALL,
  PokeballType.MASTER_BALL,
] as const;
/** Every biome, in BiomeId order (the IDs have gaps). */
export const BIOMES: readonly BiomeId[] = Object.values(BiomeId);
/** Every stage kind, for the stage one-hot. */
export const STAGE_KINDS = [
  "command",
  "target",
  "switch",
  "checkSwitch",
  "reward",
  "itemTarget",
  "learnMove",
  "evolution",
  "revive",
  "biome",
  "mysteryEncounter",
  "mePokemon",
  "meSubOption",
  "catch",
] as const satisfies readonly StageObs["kind"][];

// #endregion
// #region actions

/** Slots per block of the action space, in order. */
export const ACTION_BLOCKS = {
  /** Move slot, then the same four with `tera`. */
  move: MAX_MOVES * 2,
  /** BattlerIndex 0-3. */
  target: 4,
  /** Party slot. Answers `command`, `switch` and `checkSwitch`; the stage one-hot tells them apart. */
  switch: MAX_PARTY,
  /** By position in BALLS. */
  ball: BALLS.length,
  run: 1,
  stay: 1,
  reward: MAX_REWARDS,
  buy: MAX_SHOP,
  reroll: 1,
  skipReward: 1,
  /** itemTarget with neither `move` nor `fuseWith`: party slot. */
  itemTarget: MAX_PARTY,
  /** itemTarget with `move` (PP items' move slot, Memory Mushroom's relearn index): party slot × move. */
  itemTargetMove: MAX_PARTY * MAX_RELEARN_MOVES,
  /** itemTarget with `fuseWith` (DNA Splicers): party slot × the other party slot. */
  itemTargetFuse: MAX_PARTY * MAX_PARTY,
  /** Move slot to forget. */
  learnMove: MAX_MOVES,
  skipMove: 1,
  /** By position in BIOMES. */
  biome: BIOMES.length,
  evolve: 1,
  cancelEvolution: 1,
  release: MAX_PARTY,
  keepParty: 1,
  revive: MAX_PARTY,
  meOption: MAX_ME_OPTIONS,
  mePokemon: MAX_PARTY,
  meSubOption: MAX_ME_SUB_OPTIONS,
} as const;

export type ActionBlock = keyof typeof ACTION_BLOCKS;

/** First index of each block. */
export const ACTION_OFFSETS = (() => {
  let offset = 0;
  const offsets = {} as Record<ActionBlock, number>;
  for (const [block, size] of Object.entries(ACTION_BLOCKS) as [ActionBlock, number][]) {
    offsets[block] = offset;
    offset += size;
  }
  return offsets;
})();

export const N_ACTIONS = Object.values(ACTION_BLOCKS).reduce((a, b) => a + b, 0);

/** The index of `action` in the action space, or `null` if it is past a cap and has no slot. */
export function actionIndex(action: Action): number | null {
  let block: ActionBlock;
  let i = 0;
  switch (action.kind) {
    case "move":
      block = "move";
      i = cell(action.tera ? 1 : 0, action.slot, MAX_MOVES);
      break;
    case "switch":
      block = "switch";
      i = action.partySlot;
      break;
    case "ball":
      block = "ball";
      i = BALLS.indexOf(action.ball as (typeof BALLS)[number]);
      break;
    case "run":
      block = "run";
      break;
    case "target":
      block = "target";
      i = action.target;
      break;
    case "stay":
      block = "stay";
      break;
    case "reward":
      block = "reward";
      i = action.index;
      break;
    case "buy":
      block = "buy";
      i = action.index;
      break;
    case "reroll":
      block = "reroll";
      break;
    case "skipReward":
      block = "skipReward";
      break;
    case "itemTarget":
      // `move` and `fuseWith` can be 0, so test for presence, not truthiness.
      if (action.move !== undefined) {
        block = "itemTargetMove";
        i = cell(action.partySlot, action.move, MAX_RELEARN_MOVES);
      } else if (action.fuseWith === undefined) {
        block = "itemTarget";
        i = action.partySlot;
      } else {
        block = "itemTargetFuse";
        i = cell(action.partySlot, action.fuseWith, MAX_PARTY);
      }
      break;
    case "learnMove":
      block = "learnMove";
      i = action.forget;
      break;
    case "biome":
      block = "biome";
      i = BIOMES.indexOf(action.biome);
      break;
    case "cancelEvolution":
      block = "cancelEvolution";
      break;
    case "evolve":
      block = "evolve";
      break;
    case "keepParty":
      block = "keepParty";
      break;
    case "meOption":
      block = "meOption";
      i = action.index;
      break;
    case "mePokemon":
      block = "mePokemon";
      i = action.partySlot;
      break;
    case "meSubOption":
      block = "meSubOption";
      i = action.index;
      break;
    case "release":
      block = "release";
      i = action.partySlot;
      break;
    case "revive":
      block = "revive";
      i = action.partySlot;
      break;
    case "skipMove":
      block = "skipMove";
      break;
  }
  // Past a cap (or a column past its width, from cell()): no slot.
  return i >= 0 && i < ACTION_BLOCKS[block] ? ACTION_OFFSETS[block] + i : null;
}

/** Position of (row, col) in a row-major block `cols` wide, or -1 if `col` doesn't fit. */
function cell(row: number, col: number, cols: number): number {
  return col < cols ? row * cols + col : -1;
}

/** The mask of the legal actions: `mask[i]` is true iff some legal action has index `i`. */
export function actionMask(legal: readonly Action[]): boolean[] {
  const mask = new Array<boolean>(N_ACTIONS).fill(false);
  for (const action of legal) {
    const index = actionIndex(action);
    if (index !== null) {
      mask[index] = true;
    }
  }
  if (!mask.includes(true)) {
    throw new Error(`No legal action has a slot: ${JSON.stringify(legal)}`);
  }
  return mask;
}

/** The legal action at `index`. Throws if `index` is masked. */
export function decodeAction(index: number, legal: readonly Action[]): Action {
  const action = legal.find(a => actionIndex(a) === index);
  if (action === undefined) {
    throw new Error(`Action index ${index} is not legal; legal: ${JSON.stringify(legal)}`);
  }
  return action;
}

// #endregion
// #region vocabularies

const ARENA_TAG_TYPES: readonly string[] = Object.values(ArenaTagType);

function maxValue(e: object): number {
  return Math.max(...Object.values(e).filter(v => typeof v === "number"));
}

/** Item keys in a fixed order, for item ID slots. `modifierTypes` is filled when the game starts. */
let itemKeys: Map<string, number> | null = null;

function itemIndex(key: string): number {
  itemKeys ??= new Map(
    Object.keys(modifierTypes)
      .sort()
      .map((k, i) => [k, i]),
  );
  const index = itemKeys.get(key);
  if (index === undefined) {
    throw new Error(`Unknown item key ${key}`);
  }
  return index;
}

/** The size of each vocabulary: its largest ID + 2, as slots hold `id + 1` and 0 for none. */
function computeVocabSizes() {
  return {
    species: maxValue(SpeciesId) + 2,
    /** Form indices of species and fused species. */
    form: Math.max(...speciesDataRegistry.getAllSpecies().map(s => s.forms.length)) + 1,
    /** PokemonType.UNKNOWN (-1) is written as 0, like none. */
    type: maxValue(PokemonType) + 2,
    nature: maxValue(Nature) + 2,
    ability: maxValue(AbilityId) + 2,
    move: maxValue(MoveId) + 2,
    item: Object.keys(modifierTypes).length + 1,
    /** An item's first numeric argument: a TM's move, a berry, stat, type, evolution item... TMs' are the largest. */
    itemArg: maxValue(MoveId) + 2,
    biome: maxValue(BiomeId) + 2,
    arenaTag: ARENA_TAG_TYPES.length + 1,
    trainerType: maxValue(TrainerType) + 2,
    meType: maxValue(MysteryEncounterType) + 2,
  };
}

export type Vocab = keyof ReturnType<typeof computeVocabSizes>;

let cachedSizes: Record<Vocab, number> | null = null;

/** Vocabulary sizes. Item keys and species forms are filled when the game starts, so this is computed on first use. */
export function vocabSizes(): Record<Vocab, number> {
  cachedSizes ??= computeVocabSizes();
  return cachedSizes;
}

// #endregion
// #region observation

/** Appends values to the observation vector. */
export class Writer {
  readonly values: number[] = [];

  /** If given, gets the vocabulary of every ID slot written, by index. */
  private readonly ids: Map<number, Vocab> | undefined;

  constructor(ids?: Map<number, Vocab>) {
    this.ids = ids;
  }

  num(x: number): void {
    this.values.push(x);
  }

  flag(b: boolean): void {
    this.values.push(b ? 1 : 0);
  }

  /** An ID slot of `vocab`: `id + 1`, or 0 for none or unknown (null or -1). Throws if `id` is out of range. */
  id(vocab: Vocab, id: number | null): void {
    const value = id == null ? 0 : id + 1;
    if (!(value >= 0 && value < vocabSizes()[vocab])) {
      throw new Error(`ID ${id} is out of range for ${vocab} (size ${vocabSizes()[vocab]})`);
    }
    this.ids?.set(this.values.length, vocab);
    this.values.push(value);
  }

  /** `size` values, 1 at `index` (all 0 if `index` is null or out of range). */
  oneHot(index: number | null, size: number): void {
    for (let i = 0; i < size; i++) {
      this.values.push(i === index ? 1 : 0);
    }
  }

  /** `size` values, 1 at each of `indices`. */
  multiHot(indices: Iterable<number>, size: number): void {
    const set = new Set(indices);
    for (let i = 0; i < size; i++) {
      this.values.push(set.has(i) ? 1 : 0);
    }
  }

  /** Run `write`, then pad with zeros to exactly `width` values. Throws if `write` wrote more. */
  fixed(width: number, write: () => void): void {
    const start = this.values.length;
    write();
    const written = this.values.length - start;
    if (written > width) {
      throw new Error(`Wrote ${written} values into a block of ${width}`);
    }
    for (let i = written; i < width; i++) {
      this.values.push(0);
    }
  }

  /** `max` blocks of `width`: `write(item)` for each item that is not null (up to `max`), zeros otherwise. */
  slots<T>(items: readonly (T | null)[], max: number, width: number, write: (item: T) => void): void {
    for (let i = 0; i < max; i++) {
      const item = items[i] ?? null;
      this.fixed(width, () => {
        if (item !== null) {
          write(item);
        }
      });
    }
  }
}

/** Item ID, its first numeric argument (berry, stat, type, TM move...), stack count, battles left. */
const ITEM_WIDTH = 5;

/** An item's first numeric argument, as an ID. Shuckle Juice's is a stat change that can be negative: left out. */
function itemArg(args: readonly (number | string)[]): number | null {
  const arg = args[0];
  return typeof arg === "number" && arg >= 0 ? arg : null;
}

function encodeItem(w: Writer, item: Pick<ItemObs, "id" | "args"> & Partial<ItemObs>): void {
  w.id("item", itemIndex(item.id));
  w.id("itemArg", itemArg(item.args));
  w.num((item.count ?? 0) / 10);
  w.flag(item.battlesLeft != null);
  w.num((item.battlesLeft ?? 0) / 10);
}

const RUN_WIDTH = 3 + BALLS.length + MAX_RUN_MODIFIERS * ITEM_WIDTH;

function encodeRun(w: Writer, run: RunObs): void {
  w.num(run.wave / 200);
  w.id("biome", run.biomeId);
  w.num(Math.log10(1 + run.money) / 6);
  for (const ball of BALLS) {
    w.num((run.pokeballs[ball] ?? 0) / 10);
  }
  w.slots(run.modifiers, MAX_RUN_MODIFIERS, ITEM_WIDTH, m => encodeItem(w, m));
}

/** Weather (10 types) or terrain (5): type, turns left, lasts indefinitely. */
function encodeFieldEffect(w: Writer, effect: FieldEffectObs | null, types: number): void {
  w.oneHot(effect?.type ?? null, types);
  w.num((effect?.turnsLeft ?? 0) / 8);
  w.flag(effect != null && effect.turnsLeft === 0);
}

/** Tag type, side (both, player, enemy), turns left, lasts indefinitely, hazard layers. */
const ARENA_TAG_WIDTH = 1 + 3 + 3;
/** Present, sent out, species once sent out, fainted, statused. */
const TRAY_BALL_WIDTH = 5;
const TRAINER_WIDTH = 2 + 3 + MAX_PARTY * TRAY_BALL_WIDTH;

function encodeBattle(w: Writer, battle: BattleObs): void {
  w.oneHot(battle.battleType, 4);
  w.flag(battle.double);
  w.num(battle.turn / 20);
  encodeFieldEffect(w, battle.weather, 10);
  encodeFieldEffect(w, battle.terrain, 5);
  w.slots(battle.arenaTags, MAX_ARENA_TAGS, ARENA_TAG_WIDTH, tag => {
    w.id("arenaTag", ARENA_TAG_TYPES.indexOf(tag.type));
    w.oneHot(tag.side, 3);
    w.num(tag.turnsLeft / 8);
    w.flag(tag.turnsLeft === 0);
    w.num(tag.layers / 3);
  });
  const trainer = battle.trainer;
  w.flag(trainer !== null);
  w.id("trainerType", trainer?.trainerType ?? null);
  w.oneHot(trainer?.variant ?? null, 3);
  w.slots(trainer?.party ?? [], MAX_PARTY, TRAY_BALL_WIDTH, ball => {
    w.flag(true);
    w.flag(ball.seenSpeciesId !== null);
    w.id("species", ball.seenSpeciesId);
    w.flag(ball.fainted);
    w.flag(ball.statused);
  });
  w.slots(battle.enemyModifiers, MAX_ENEMY_MODIFIERS, ITEM_WIDTH, m => encodeItem(w, m));
  // By field slot, so an enemy keeps its slot when its ally faints.
  const enemies = Array.from({ length: MAX_FIELD }, (_, i) => battle.enemies.find(e => e.fieldIndex === i) ?? null);
  w.slots(enemies, MAX_FIELD, ENEMY_WIDTH, e => encodeEnemy(w, e));
}

/** Visible battler tags, as a multi-hot in VISIBLE_BATTLER_TAGS order. */
const BATTLER_TAGS: readonly string[] = [...VISIBLE_BATTLER_TAGS];

/** Species, form, fused species, fused form. */
const SPECIES_WIDTH = 4;

function encodeSpecies(w: Writer, p: OwnPokemonObs | EnemyPokemonObs): void {
  w.id("species", p.speciesId);
  w.id("form", p.formIndex);
  w.id("species", p.fusionSpeciesId);
  w.id("form", p.fusionFormIndex);
}

/** Up to three types (Forest's Curse and Trick-or-Treat add a third). */
const TYPES_WIDTH = 3;

function encodeTypes(w: Writer, types: readonly number[]): void {
  for (let i = 0; i < TYPES_WIDTH; i++) {
    w.id("type", types[i] ?? null);
  }
}

/** Gender: genderless (-1), male, female. */
const GENDER_WIDTH = 3;
/** StatusEffect NONE..FAINT. */
const STATUS_WIDTH = 8;
/** Stat stages, then visible battler tags. */
const FIELD_WIDTH = 7 + BATTLER_TAGS.length;

function encodeField(w: Writer, field: FieldObs): void {
  for (const stage of field.statStages) {
    w.num(stage / 6);
  }
  w.multiHot(
    field.tags.map(t => BATTLER_TAGS.indexOf(t)),
    BATTLER_TAGS.length,
  );
}

/**
 * Move ID, PP left, max PP, then what the fight menu shows of it: its type (as the user would use it), its
 * category (physical, special, status), whether it has a fixed power and the power, whether it can miss
 * and the accuracy. Category, power and accuracy are the move's static data (as in bridge/static-data.ts).
 */
const OWN_MOVE_WIDTH = 3 + 1 + 3 + 2 + 2;

export const OWN_WIDTH =
  SPECIES_WIDTH
  + 2
  + GENDER_WIDTH
  + 1
  + 1
  + 1
  + 2
  + 2
  + TYPES_WIDTH
  + 1
  + 6
  + 6
  + STATUS_WIDTH
  + 3
  + 3
  + MAX_MOVES * OWN_MOVE_WIDTH
  + MAX_HELD_ITEMS * ITEM_WIDTH
  + FIELD_WIDTH;

/** One of the player's Pokémon, in OWN_WIDTH values. */
function encodeOwnPokemon(w: Writer, p: OwnPokemonObs): void {
  encodeSpecies(w, p);
  w.num(p.level / 100);
  // Total EXP alone says little; what is left to the next level is what the summary bar shows.
  w.num(Math.log10(1 + p.expToNext) / 6);
  w.oneHot(p.gender + 1, GENDER_WIDTH);
  w.flag(p.shiny);
  w.id("nature", p.nature);
  w.id("ability", p.abilityId);
  // Not unlocked, not unknown: our own passive is always known.
  w.flag(p.passiveAbilityId !== null);
  w.id("ability", p.passiveAbilityId);
  w.id("type", p.teraType);
  w.flag(p.terastallized);
  encodeTypes(w, p.types);
  w.num(p.stats[0] > 0 ? p.hp / p.stats[0] : 0);
  for (const stat of p.stats) {
    w.num(stat / 500);
  }
  for (const iv of p.ivs) {
    w.num(iv / 31);
  }
  w.oneHot(p.status, STATUS_WIDTH);
  w.flag(p.pokerus);
  w.num(p.friendship / 255);
  w.num(p.luck / 14);
  w.oneHot(p.fieldIndex + 1, 3);
  w.slots(p.moves, MAX_MOVES, OWN_MOVE_WIDTH, m => {
    w.id("move", m.moveId);
    w.num(m.maxPp > 0 ? m.pp / m.maxPp : 0);
    w.num(m.maxPp / 64);
    encodeMoveData(w, m.moveId, m.type);
  });
  w.slots(p.items, MAX_HELD_ITEMS, ITEM_WIDTH, item => encodeItem(w, item));
  encodeField(w, p.field);
}

/** A move's type ID, category one-hot, has-a-fixed-power flag and power, can-miss flag and accuracy: 8 values. */
function encodeMoveData(w: Writer, moveId: number, type: number): void {
  const data = allMoves[moveId];
  w.id("type", type);
  w.oneHot(data.category, 3);
  // -1 for no fixed power (status moves, Low Kick...) and for never missing: the menu shows "---".
  w.flag(data.power >= 0);
  w.num(Math.max(data.power, 0) / 100);
  w.flag(data.accuracy >= 0);
  w.num(Math.max(data.accuracy, 0) / 100);
}

/**
 * Known, move ID, PP used, then the move's static data as for our own moves: its type (the move's own: how
 * the enemy's ability would change it isn't shown), category, has a fixed power and the power, can miss and
 * the accuracy. A padded slot (all 0) is a move not seen yet.
 */
const ENEMY_MOVE_WIDTH = 3 + 1 + 3 + 2 + 2;

export const ENEMY_WIDTH =
  SPECIES_WIDTH
  + 1
  + GENDER_WIDTH
  + 1
  + TYPES_WIDTH
  + 2
  + 3
  + STATUS_WIDTH
  + MAX_HELD_ITEMS * ITEM_WIDTH
  + MAX_MOVES * ENEMY_MOVE_WIDTH
  + 2
  + 2
  + FIELD_WIDTH;

/** An enemy on the field, in ENEMY_WIDTH values. */
function encodeEnemy(w: Writer, e: EnemyPokemonObs): void {
  encodeSpecies(w, e);
  w.num(e.level / 100);
  w.oneHot(e.gender + 1, GENDER_WIDTH);
  w.flag(e.shiny);
  encodeTypes(w, e.types);
  w.flag(e.terastallized);
  w.id("type", e.teraType);
  w.num(e.hp);
  w.num(e.bossSegments / 5);
  w.num(e.bossSegmentIndex / 5);
  w.oneHot(e.status, STATUS_WIDTH);
  w.slots(e.items, MAX_HELD_ITEMS, ITEM_WIDTH, item => encodeItem(w, item));
  w.slots(e.revealedMoves, MAX_MOVES, ENEMY_MOVE_WIDTH, m => {
    w.flag(true);
    w.id("move", m.moveId);
    w.num(m.ppUsed / 32);
    encodeMoveData(w, m.moveId, allMoves[m.moveId].type);
  });
  // Known flag first: an unrevealed ability is (0, 0), AbilityId.NONE revealed would be (1, 1).
  w.flag(e.revealedAbilityId !== null);
  w.id("ability", e.revealedAbilityId);
  w.flag(e.revealedPassiveId !== null);
  w.id("ability", e.revealedPassiveId);
  encodeField(w, e.field);
}

const BATTLE_WIDTH =
  4
  + 2
  + (10 + 2)
  + (5 + 2)
  + MAX_ARENA_TAGS * ARENA_TAG_WIDTH
  + TRAINER_WIDTH
  + MAX_ENEMY_MODIFIERS * ITEM_WIDTH
  + MAX_FIELD * ENEMY_WIDTH;

/** MysteryEncounterTier, whose values are spawn weights rather than positions. */
const ME_TIERS = [
  MysteryEncounterTier.COMMON,
  MysteryEncounterTier.GREAT,
  MysteryEncounterTier.ULTRA,
  MysteryEncounterTier.ROGUE,
  MysteryEncounterTier.MASTER,
];
/** ModifierTier COMMON..LUXURY. */
const MODIFIER_TIERS = 6;
/** Item ID, first numeric argument, tier, cost, tier upgrades. */
const REWARD_WIDTH = 2 + MODIFIER_TIERS + 2;
/** Present, greyed out, highlighted. Labels and tooltips are text: the encounter type and index stand in. */
const ME_OPTION_WIDTH = 3;

/**
 * One block per stage layout, side by side: a stage fills its own block and leaves the others zero, so an ID
 * slot holds the same vocabulary at every stage. Stages share a block where their ID slots agree.
 */
const STAGE_BLOCKS = {
  /** command, switch, checkSwitch; target adds its move. */
  fieldSlot: MAX_FIELD + 1,
  reward: (MAX_REWARDS + MAX_SHOP) * REWARD_WIDTH + 2,
  itemTarget: ITEM_WIDTH,
  learnMove: MAX_PARTY + 1,
  evolution: MAX_PARTY + 1,
  biome: BIOMES.length,
  /** mysteryEncounter, mePokemon and meSubOption: the encounter type, then each stage's own values. */
  mysteryEncounter: Math.max(
    1 + ME_TIERS.length + 1 + MAX_ME_OPTIONS * ME_OPTION_WIDTH,
    1 + MAX_ME_OPTIONS,
    1 + MAX_ME_OPTIONS + MAX_ME_SUB_OPTIONS,
  ),
  catch: OWN_WIDTH,
};

const STAGE_BLOCK: Record<StageObs["kind"], keyof typeof STAGE_BLOCKS | null> = {
  command: "fieldSlot",
  target: "fieldSlot",
  switch: "fieldSlot",
  checkSwitch: "fieldSlot",
  reward: "reward",
  itemTarget: "itemTarget",
  learnMove: "learnMove",
  evolution: "evolution",
  revive: null,
  biome: "biome",
  mysteryEncounter: "mysteryEncounter",
  mePokemon: "mysteryEncounter",
  meSubOption: "mysteryEncounter",
  catch: "catch",
};

export const STAGE_WIDTH = Object.values(STAGE_BLOCKS).reduce((a, b) => a + b, 0);

function encodeReward(w: Writer, option: RewardOptionObs): void {
  w.id("item", itemIndex(option.id));
  w.id("itemArg", itemArg(option.args));
  w.oneHot(option.tier, MODIFIER_TIERS);
  w.num(Math.log10(1 + option.cost) / 6);
  w.num(option.upgradeCount / 3);
}

/** The stage-specific part, in STAGE_WIDTH values: the stage's own block of STAGE_BLOCKS, zeros elsewhere. */
function encodeStage(w: Writer, stage: StageObs): void {
  for (const [block, width] of Object.entries(STAGE_BLOCKS)) {
    w.fixed(width, () => {
      if (block === STAGE_BLOCK[stage.kind]) {
        encodeStageBlock(w, stage);
      }
    });
  }
}

function encodeStageBlock(w: Writer, stage: StageObs): void {
  switch (stage.kind) {
    case "command":
    case "switch":
    case "checkSwitch":
      w.oneHot(stage.fieldIndex, MAX_FIELD);
      return;
    case "target":
      w.oneHot(stage.fieldIndex, MAX_FIELD);
      w.id("move", stage.moveId);
      return;
    case "reward":
      w.slots(stage.options, MAX_REWARDS, REWARD_WIDTH, o => encodeReward(w, o));
      w.slots(stage.shop, MAX_SHOP, REWARD_WIDTH, o => encodeReward(w, o));
      // -1 when the screen offers no reroll (only the shop is left).
      w.flag(stage.rerollCost >= 0);
      w.num(Math.log10(1 + Math.max(0, stage.rerollCost)) / 6);
      return;
    case "itemTarget":
      encodeItem(w, stage.item);
      return;
    case "learnMove":
      w.oneHot(stage.partySlot, MAX_PARTY);
      w.id("move", stage.moveId);
      return;
    case "evolution":
      w.oneHot(stage.partySlot, MAX_PARTY);
      w.id("species", stage.speciesId);
      return;
    case "revive":
      return;
    case "biome":
      // Same positions as the biome block of the action space.
      w.multiHot(
        stage.choices.map(b => BIOMES.indexOf(b as BiomeId)),
        BIOMES.length,
      );
      return;
    case "mysteryEncounter":
      w.id("meType", stage.encounterType);
      w.oneHot(ME_TIERS.indexOf(stage.tier), ME_TIERS.length);
      w.flag(stage.followUp);
      w.slots(stage.options, MAX_ME_OPTIONS, ME_OPTION_WIDTH, o => {
        w.flag(true);
        w.flag(o.disabled);
        w.flag(o.special);
      });
      return;
    case "mePokemon":
      w.id("meType", stage.encounterType);
      w.oneHot(stage.option, MAX_ME_OPTIONS);
      return;
    case "meSubOption":
      w.id("meType", stage.encounterType);
      w.oneHot(stage.option, MAX_ME_OPTIONS);
      w.multiHot(range(Math.min(stage.labels.length, MAX_ME_SUB_OPTIONS)), MAX_ME_SUB_OPTIONS);
      return;
    case "catch":
      encodeOwnPokemon(w, stage.pokemon);
      return;
  }
}

function range(n: number): number[] {
  return Array.from({ length: n }, (_, i) => i);
}

export const OBS_DIM = STAGE_KINDS.length + STAGE_WIDTH + RUN_WIDTH + MAX_PARTY * OWN_WIDTH + BATTLE_WIDTH;

/** The observation as OBS_DIM numbers. `ids`, if given, gets the vocabulary of every ID slot written, by index. */
export function encodeObservation(obs: Observation, ids?: Map<number, Vocab>): number[] {
  const w = new Writer(ids);
  w.oneHot(STAGE_KINDS.indexOf(obs.stage.kind), STAGE_KINDS.length);
  w.fixed(STAGE_WIDTH, () => encodeStage(w, obs.stage));
  w.fixed(RUN_WIDTH, () => encodeRun(w, obs.run));
  w.slots(obs.party, MAX_PARTY, OWN_WIDTH, p => encodeOwnPokemon(w, p));
  w.fixed(BATTLE_WIDTH, () => encodeBattle(w, obs.battle));
  return w.values;
}

/** What the network needs to embed the ID slots: each vocabulary's size and the indices of its slots. */
export interface ObsSpec {
  obs_dim: number;
  vocabs: Record<Vocab, { size: number; slots: number[] }>;
}

/**
 * The ID slots of the observation vector, found by encoding `observations`, which between them must write
 * every slot. Throws if two of them put different vocabularies at one index.
 */
export function obsSpec(observations: readonly Observation[]): ObsSpec {
  const all = new Map<number, Vocab>();
  for (const obs of observations) {
    const ids = new Map<number, Vocab>();
    encodeObservation(obs, ids);
    for (const [index, vocab] of ids) {
      if ((all.get(index) ?? vocab) !== vocab) {
        throw new Error(`Index ${index} is a ${all.get(index)} slot and a ${vocab} slot`);
      }
      all.set(index, vocab);
    }
  }
  const sizes = vocabSizes();
  const vocabs = {} as ObsSpec["vocabs"];
  for (const vocab of Object.keys(sizes) as Vocab[]) {
    const slots = [...all].filter(([, v]) => v === vocab).map(([index]) => index);
    vocabs[vocab] = { size: sizes[vocab], slots: slots.sort((a, b) => a - b) };
  }
  return { obs_dim: OBS_DIM, vocabs };
}

// #endregion
