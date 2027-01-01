# cznlib 性能矩阵工具（A4）

`tools/cznlib/benchmark_matrix.py` 生成可复跑的 96 格性能矩阵模板，并把 `log_to_csv.py` 产出的快照明细 CSV 按独立运行汇总。只读本地 CSV/JSON，不启动游戏、不访问 Mod 运行时。

## 矩阵定义

- 角色：梅玲 `meilin`、友纪 `yuki`、凛 `lin`、千鹤 `chizuru`
- 首次演出：`ug`、`ux` 分开作为首次演出
- 开关：预热 `warmup` 开/关 × 合批 `spine_batch` 开/关
- 每组 3 次独立冷启动
- 合计 `4 × 2 × 2 × 2 × 3 = 96` 个计划格

```powershell
# 生成计划模板（96 行）
python tools/cznlib/benchmark_matrix.py plan --out-dir tmp/czn-phase2/matrix

# 先转换真实日志（沿用 log_to_csv.py 的 --context/CLI 上下文入口）
python tools/cznlib/log_to_csv.py --log <run.log> --out tmp/czn-phase2/matrix/run.csv --context <run_context.json>

# 可选：runs JSON 为会话/run 补充设备、画质、包版本、run_id、cold_start
# {
#   "runs": {
#     "<session 或 run_id>": {
#       "run_id": "meilin-ug-warmup-on-spine_batch-on-01",
#       "device": "device-A", "quality": "high", "game_build": "0.115.0",
#       "cold_start": 1
#     }
#   }
# }

# 汇总一个或多个转换后的 CSV
python tools/cznlib/benchmark_matrix.py aggregate `
  --input tmp/czn-phase2/matrix/run.csv --runs tmp/czn-phase2/matrix/runs.json `
  --out-dir tmp/czn-phase2/matrix/summary
```

输出（均在指定 `--out-dir` 下）：

- `plan.csv` / `plan.json`：96 个计划格、预期 session、采样入口与未验证标记、待填的 `device/quality/game_build`
- `summary.csv` / `summary.json` / `summary.md` / `aggregate_meta.json`：每组原始值、有效次数、缺测原因、组内中位数（汇总结果）

## 采样入口与合批条件

| 角色 | UG / UX 首次演出采样 | 连击窗口 |
| --- | --- | --- |
| 梅玲 | `MeiLinPresentation.BeginCinematic` 取得 `CznActionLease(Cinematic)` 时自动采样 | `MeiLinAttackMovementController` |
| 友纪 | `YukiUgPresentation` 和 `YukiUxPresentation` 调用 `BeginCinematic` | `YukiMeleeTeleportAttackPatch` |
| 凛 | 在友纪入口开启采样后分派到 `LinUgAttack` 或 `LinUxAttack` | `LinCloseCombatMotion` |
| 千鹤 | 在友纪入口开启采样后分派到 `ChizuruSkin.PlayCardUgAsync` 或 `PlayCardUxAsync` | `ChizuruAnimationCoordinator` |

`wired` 表示代码已接线。采样窗口覆盖皮肤回调，可能包括冷却或瞬间模式跳过演出的情况。只录入实际播出的首次演出，采集前开启 `CznBenchmark.Enabled`，同一观察点调用 `CznDebug.DumpResourceSnapshot()`。独立冷启动各用唯一 session。同一 session 多个 run_id 或元数据与快照冲突时按无效处理。

`CZNLIB_WARMUP`、`CZNLIB_SPINE_BATCH` 和 `CZNLIB_BENCHMARK` 接受 `on/off`。旧开关仍有优先权，`CZN_DISABLE_WARMUP=1` 关闭公共预热，`CZN_DISABLE_SPINE_BATCH=1` 关闭合批，另需核对 `DAHLIA_DISABLE_SPINE_BATCH`。合批需要显式进入 `CznSpineBatcher` 的升级路径，原生 `SpineSprite` 带自定义脚本、依赖骨槽节点或加载失败时可能跳过。梅玲与友纪的 `CznOneShotVfxPool` 保留原生节点，两个自定义皮肤也没有直接申请升级。四套均保留 `condition_unverified`，记录 `cznlib.spine_batch` 的 `upgraded/skipped/failed` 增量，并隔离其他 Mod 进行归因。仅切换开关无法证明合批命中。

## 汇总规则

- **按独立运行归组**：优先用 `run_id`，没有则用 `session`；同一 run/session 的连续快照只算 1 次冷启动，保留第一个有效快照，其余计入 `snapshots_seen` / `snapshots_ignored`，绝不因快照条数增加 `valid_runs`。同一 `run_id` 出现不同角色/UG/UX/开关/设备/画质/包版本时整组判无效 `run_context_conflict`。
- **不跨会话串项**：每行独立读取上下文，不从上一行继承；缺角色/UG/UX/开关/benchmark 上下文即无效。
- **无效数据**：输入 `valid=0`、缺字段（保留空值不填 0）、`nan/inf`、负数、`combo_frames=0`、`first_cinematic_max_ms=0`、`benchmark_enabled=False`、上下文 `benchmark=off`、未知角色均无效并在 `missing_reasons` 留原因。
- **可比较条件**：汇总按 `character × ugux × warmup × spine_batch × device × quality × game_build` 分组；不同设备/画质/包版本永不合并。缺任一项 `comparability_complete=0` 并标 `comparability_incomplete`，不得与完整条件行直接比较。
- **缺测**：每个条件组默认规划 3 次冷启动；`missing_cold_starts = max(0, 3 - valid_runs)` 写入 `missing_reasons`。没有任何样本的 32 个计划条件组也会输出行并标 `no_valid_data`。
- **连击 P99 与全体帧 P99**：快照只有单次运行的 `combo_p99_ms`，`combo_p99_cross_run_median_ms` 是各独立运行 `combo_p99_ms` 的跨次中位数；它不是全体帧 P99。快照不含逐帧样本，`all_frames_p99_ms` 保持空并在 `all_frames_p99_reason` 注明不可计算，不能把两者混用或宣传为全体帧 P99。

## 自测

```powershell
python tools/cznlib/test_benchmark_matrix.py
```

自测使用合成行与 `samples/` 样本验证工具行为；样本只用于验证工具，**无真实有效冷启动样本时不下任何优化结论、不改默认开关**。
