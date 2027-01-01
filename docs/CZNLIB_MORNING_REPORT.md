# cznlib 第二阶段 · DevEco 夜间晨报

> 后续复核已补齐 A4 和 D1–D3，并开始合并首帧、预热和原生特效池。下文保留夜间批次结束时的记录。最新状态见[迁移清单](CZNLIB_TODO.md)。

日期：2027-01-01（夜间批次 A–E，外部队列串行）。工作区 `E:\DATA\GODOT\MyMod`，三仓库分支均为 `feat/cznlib-combat-motion`，`dahlia` 仅只读参照未修改。本报告基于本地仓库、静态审计工具、无头探针与合成样本，**未启动游戏、未做实机渲染/性能采样，未修改运行时代码、资源、默认开关或用户配置**。

## 首段：状态总览

- **已完成**：A2/A3（真实快照上下文入口、样本与自测，提交 `aec18704`）；B1–B4（资源扫描、引用/预热审计、`docs/CZNLIB_ASSET_AUDIT.md`）；C1–C4（重复实现/热点/兼容审计、`docs/CZNLIB_RUNTIME_AUDIT.md`）；E1/E2（复核、回归、清单勾选、本晨报与推送）。A1 四项工具复跑已在 E 批复核通过；原有单测仍为 132。
- **受阻/未完成**：**A4 未实现**（`tools/cznlib/` 无性能矩阵模板/汇总工具，无 `96` 格计划与汇总产物）；**D1–D3 整批未执行**（D 会话在读取记忆目录时权限被拒，3 条工具事件后退出，`cznlib` 仍停在基线 `f7554d8`，未新增生命周期用例、未改 `VerifyCombatMotion.cs`、未增接入文档）。A 批未生成本地 `A/result.md`，D 批未生成 `D/result.md`。
- **必须人工确认**：是否补跑 A4 与 D 批；B/C 报告的静态候选（缺资源、拼写错误、`dahlia.json` 中 cznlib 版本门槛、`YukiMod/tmpmods/` 历史残留）是否修复；任何优化/默认值调整必须等实机测量，不能依据本夜静态证据下结论。

## 三仓库提交、分支与推送

| 仓库 | 分支 | 本地 HEAD | 远端 `feat/cznlib-combat-motion` | 工作区 |
|---|---|---|---|---|
| `MeiLinMod-sts2` | `feat/cznlib-combat-motion` | 见下方“本报告提交” | 推送后以 `git ls-remote` 核对一致 | 仅本报告/清单改动入库；`tmp/` 不入库 |
| `cznlib` | `feat/cznlib-combat-motion` | `f7554d8` | `f7554d8` 一致 | 干净（D 批未做） |
| `YukiMod` | `feat/cznlib-combat-motion` | `1122bdc` | `1122bdc` 一致 | 无改动；仅已有未跟踪 `tools/__pycache__/` |

`MeiLinMod-sts2` 夜间提交：`aec18704`（A2/A3）、`610da1d2`（B1/B2 工具）、`a58fc294`（B3 工具）、`7697a471`（B4 报告）、`4f015866`（C 工具）、`7055631a`（C4 报告）。各提交均只暂存精确路径，推送至 `origin HEAD:refs/heads/feat/cznlib-combat-motion` 并以 `git ls-remote` 核对；未强推、未重置、未切分支、未合并。E 批报告与清单更新的最后一次提交号写在 `tmp/deveco-night/E/result.md`。

## 测试与退出码（本批 E1 复核）

均从 `MeiLinMod-sts2` 执行，日志保存在 `tmp/deveco-night/E/`：

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `python tools/cznlib/test_log_to_csv.py` | 0 | `SELFTEST PASS valid_rows=4 invalid_rows=6 real_snapshots=2 edge_checks=10`（合成样本） |
| `python tools/cznlib/test_asset_audit.py` | 0 | `OK`（临时目录自测：重复/缺失/动态引用/跨包等） |
| `python tools/cznlib/test_runtime_audit.py` | 0 | `Ran 6 tests ... OK` |
| `python ../YukiMod/tools/test_spine_event_inventory.py` | 0 | `VERSION 4.2.29 ANIMATIONS 61 EVENTS 0`、`UNMATCHED jump`、`UNCHANGED sha256/mtime`、`SPINE SELFTEST PASS` |
| `python ../YukiMod/tools/test_check_skin_pck.py --positive-pck tmp/czn-115/package/mods/YukiMod/YukiMod.pck` | 0 | 正向 `RESULT PASS checked=13 missing=0`；故意缺失 `RESULT FAIL checked=13 missing=1` 且退出码 1；`SELFTEST PASS` |
| `dotnet test ../cznlib/tests/cznlib.Tests/cznlib.Tests.csproj -p:RunPckExport=false -p:CopyModOnBuild=false -p:RitsuLibAutoCopy=false -p:NuGetAudit=false` | 0 | 通过 132，失败 0，跳过 0 |
| `dotnet build ../cznlib/cznlib.csproj -p:VerifyCombatMotion=true ...` | 0 | 0 警告 0 错误 |
| `godot --headless --path ../cznlib --fixed-fps 60 --quit-after 240 res://tools/godot/VerifyCombatMotion.tscn` | 0 | `CombatMotion PASS`（无头探针） |
| `dotnet build ../cznlib/cznlib.csproj ...`（常规重建） | 0 | 0 警告 0 错误，探针不进入正式构建 |

失败项 / 缺失项最短核对命令：`Test-Path tools/cznlib/*matrix*` 无匹配、`Get-ChildItem tools/cznlib` 无 A4 矩阵工具；`git -C ../cznlib log -1 --oneline` 仍为 `f7554d8`、`git -C ../cznlib status --short` 为空，说明 D 批无成果。

## 报告与完整结果路径

- 已提交报告：`docs/CZNLIB_ASSET_AUDIT.md`（B4）、`docs/CZNLIB_RUNTIME_AUDIT.md`（C4）、`docs/CZNLIB_MORNING_REPORT.md`（本晨报）。
- 本地完整结果（均不入库）：`tmp/deveco-night/A/`（仅 `dotnet_test.log`、`events.jsonl`、`stderr.log`，**无 `result.md`**）；`tmp/deveco-night/B/`（`asset_scan.*`、`asset_refs.*`、`warmup_sites.*`、`warmup_audit.md`、`result.md`）；`tmp/deveco-night/C/`（`hotspots.json`、`compat.json`、`runtime_audit_data.md`、`result.md`）；`tmp/deveco-night/D/`（仅会话事件/错误日志，**无 `result.md`，无成果**）；`tmp/deveco-night/E/`（各测试日志、本批 `result.md`）。
- 工具：`tools/cznlib/log_to_csv.py`、`README.md`、`asset_audit.py`、`warmup_audit.py`、`runtime_audit.py` 及各自 `test_*.py`。

## 证据分类（严格区分）

- **真实游戏数据**：无。本夜未启动或覆盖游戏，未连接实机，未采集真实帧耗时/显存/连击 P99。
- **无头探针**：`CombatMotion PASS`（Godot 无头探针，验证节点生命周期基线，不等于实机性能）。
- **单元/行为测试**：`cznlib.Tests` 132 项通过（含上轮与 D 未新增部分）。
- **静态检查/审计**：资源扫描 4,424 文件；引用 7,936 条及缺失/动态/外部依赖候选；热点与兼容性静态命中；均为文本/结构扫描，静态命中次数不能替代帧耗时。
- **合成样本**：`log_to_csv` 正反样本与真实格式无上下文快照样本仅用于验证工具，不代表游戏性能结论；A4 无样本/无计划。

## 前三个风险与建议下一步

1. **D 批整批缺失**：生命周期关键缺口（旧代次迟到释放、超时后新请求、交错出牌、抢占/重复释放、采集重启作用域、切档缺资源恢复）未补行为测试，Godot 探针未新增用例，接入文档缺失。建议人工补跑 D1–D3 后重新回归 `cznlib.Tests` 与无头探针。
2. **A4 与实机采样空白**：没有 96 格性能矩阵工具，也没有有效真实快照；首次 UG/UX 卡顿、合批收益、连击 P99 与全体帧 P99 均无可比数据。建议先补 A4 模板/汇总工具，再按 F1 在相同设备、画质与负载下采集真实冷启动数据；在此之前不改默认开关。
3. **静态审计候选待处置**：B 报告中的梅玲 UX 旧描述文件和陈旧 `.import`（友纪死亡立绘旧拼写经复核只是回退路径）、疑似无引用/未入包候选，以及 C 报告记录的 `dahlia.json` cznlib 版本门槛偏低与 `YukiMod/tmpmods/` 0.114 残留，均需人工复核后再决定是否修复（本夜按约束未改资源或运行时代码）。

建议下一步：先补跑 D 批与 A4；随后开展 F1 实机基线测量，再依据真实数据决定 F2/F3/F4/F5 的试点顺序；报告中所有“待测/候选”项在修复前保持未决。
