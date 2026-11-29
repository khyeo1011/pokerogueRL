# Training loop: embeddings, seeds, checkpoints, logs

2026-11-29, for issues #17 (network), #19 (training loop) and #21 (checkpoints and logs). pokerogue
v1.12.1.1 (`bdfbef6`), Node 24.19, sb3-contrib 2.9.2, Ryzen 9 9950X3D, RTX 5080.

**Result:** MaskablePPO with the embedding network trained on 16 bridges for 500k steps (29 minutes,
8,059 runs). Mean waves cleared per run rose from 7.09 (first 16k steps) to 10.23 (last 70k), and the
best run cleared 61. The 40k-step MLP run (`2026-11-28-real-bridge.md`) went from 7.39 to 8.86. This
run passed that between 100k and 200k steps. Throughput fell from 964 to 195 steps/s over the run,
because the bridges slow down as they age: on the same machine, fresh bridges do 1,018 steps/s and
the run's aged ones 239.

## The network

- The bridge names each ID slot's vocabulary (`Writer.id(vocab, id)` in `bridge/encoding.ts`).
  `obsSpec()` lists each vocabulary's size (largest ID + 2) and its slots, and
  `bridge/test/encoding.test.ts` writes them to `src/pokerogue_rl/obs_spec.json` as a file snapshot.
  The test fails when the file is stale, `scripts/test_bridge.sh encoding -u` rewrites it, and vitest
  never writes snapshots under `CI=true`. Python reads the JSON, so CI needs no submodule.
- The stage part of the observation used to be one shared block, so the same index held different
  vocabularies at different stages (the reward's first item and the catch's species at index 0). Each
  stage layout now has its own block. Stages share a block where their ID slots agree (command,
  switch, checkSwitch and target; the three mystery-encounter stages). OBS_DIM went from 2,102 to 2,382.
- 511 ID slots in 12 vocabularies: species (8,903 IDs, sparse), form, type, nature, ability, move,
  item, item argument (a TM's move, a berry, a stat...), biome, arena tag, trainer type and
  mystery-encounter type. Shuckle Juice's argument is a negative stat change, so it is left out (0).
- `network.py` embeds each vocabulary with one table shared by its slots (species and move 32 dims;
  item, item argument and ability 16; the rest 8), with 0 (none or unknown) embedding to zeros. The
  1,871 other values pass through. That gives 10,479 features, then 2×256 policy and value MLPs (5.9M
  parameters, nearly all in the two first layers). The
  spec goes in `features_extractor_kwargs`, so a saved model keeps the spec it was trained with.

## Run

`scripts/train.sh 16 --timesteps 500000 --seed 0`, with the defaults: n_steps 1024 (16,384 steps per
update), batch 512, lr 3e-4, gamma 0.999, ent_coef 0.01, 10 epochs. Output in
`runs/20261129-160555/` (not committed).

From `episodes.csv` (waves cleared per run, by the timestep the run ended at):

| Steps | Runs | Mean | Median | ≥ 10 | ≥ 20 | ≤ 5 | Best |
|---|---|---|---|---|---|---|---|
| 0–41k | 660 | 7.31 | 7 | 12.6% | 1.5% | 26.1% | 31 |
| 41k–100k | 959 | 7.92 | 7 | 18.1% | 2.3% | 25.5% | 49 |
| 100k–200k | 1,635 | 8.41 | 7 | 20.4% | 3.4% | 19.0% | 61 |
| 200k–300k | 1,596 | 9.34 | 7 | 28.3% | 4.8% | 14.4% | 49 |
| 300k–400k | 1,556 | 9.88 | 7 | 32.5% | 6.4% | 13.4% | 54 |
| 400k–508k | 1,653 | 10.11 | 7 | 33.0% | 6.2% | 11.9% | 54 |

- The median stays at 7: the agent loses less often early (≤ 5 waves: 26% → 12%) and gets far more
  often (≥ 10: 13% → 33%). The curve was still rising at the end.
- No run seed repeated (the stride works). 12 of 8,059 runs were truncated by `phaseTimeout`.
- Against the 40k-step MLP run: over its first 41k steps this run averaged 7.31, below that run's
  final 8.86 (a 100-run window). That run took about 8× more gradient steps per sample (batch 64,
  4 envs × 2048 steps, against batch 512 here), so per step it learned faster early. This run passed
  it with more data. It's not an even comparison: the network, hyperparameters and env count all differ.
- Still far below the greedy bot: its mean wave on `eval-*` is 25.05 (`2026-10-19-greedy-baseline.md`),
  about 24 waves cleared. These are training runs, not an evaluation on `eval-*`.
- The updates are large: by the end, approx_kl was 0.10 and clip_fraction 0.44 (explained variance
  0.62). A lower learning rate or `target_kl` is worth trying.

## Throughput

| Steps | Seconds per update (16,384 steps) | Steps/s |
|---|---|---|
| 16k | 17 | 964 |
| 98k | 25 | 655 |
| 262k | 48 | 341 |
| 426k | 74 | 221 |
| 508k | 84 | 195 |

The PPO update itself takes about 1 s on the GPU (the first iteration's 964 steps/s is close to the
probe's 1,018), so almost all the drop is in the bridges. Random masked actions through
`SubprocVecEnv` on 16 envs, same machine: **239 steps/s** on the run's bridges after it ended, **1,018**
on fresh ones. Each bridge had played 478–524 runs and 4,946–5,228 waves. That is a 4.3× slowdown,
worse than the halving after ~5,000 waves in `2026-10-17-throughput.md`. Restarting bridges every few
hundred runs (#20: a bridge exits after N episodes and `start_server.sh` restarts it) would keep the run
near 1,000 steps/s, about 4× faster than this one's average of 287.
