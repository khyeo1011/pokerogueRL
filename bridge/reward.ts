// Reward (issue #18): +1 per wave cleared, plus shaping from the HP bars the player sees.
//
// The shaping is potential-based (Ng, Harada & Russell 1999): each step earns potential(next) -
// potential(prev), with potential = SHAPING × (own party's HP fraction - enemies' mean HP bar fill). So
// HP removed from enemies earns reward, HP lost costs it, and a fresh enemy sent in costs back what
// knocking out the last one earned. The end of a run has potential 0, so over a run the shaping sums to
// -potential(first decision), which is 0 when both sides start at full HP: a run's return is the waves
// it cleared. Shaping steers play within a wave but can't add up to more than SHAPING over a run, so it
// can't beat clearing waves.

import type { Observation } from "./observation";

/** Scale of the shaping potential, in waves. */
export const SHAPING = 0.2;

/** SHAPING × (own party's HP fraction - enemies' mean HP bar fill; 0 with no enemy on the field). */
export function potential(obs: Observation): number {
  const hp = obs.party.reduce((sum, p) => sum + p.hp, 0);
  const maxHp = obs.party.reduce((sum, p) => sum + p.stats[0], 0);
  const enemies = obs.battle.enemies;
  const enemyHp = enemies.length > 0 ? enemies.reduce((sum, e) => sum + e.hp, 0) / enemies.length : 0;
  return SHAPING * ((maxHp > 0 ? hp / maxHp : 0) - enemyHp);
}
