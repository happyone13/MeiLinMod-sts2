# cznlib 资源与加载路径盘点（B 批）

本报告只做只读静态清点与引用校验，未修改、移动、合并或删除任何资源、运行时或素材；完整明细与原始表保存在
`tmp/deveco-night/B/`（`asset_scan.json/.md`、`asset_refs.json/.md`、`warmup_sites.json/.md`、
`warmup_audit.md`、`result.md`）。所有数量均为本地仓库源码与已导出 PCK 的静态结果，不代表实机性能数据。

## 摘要

- 扫描范围（实际资源根）：`MeiLinMod-sts2` 的 `MeiLinMod/`，`YukiMod` 的 `YukiMod/`、`images/`、`scenes/`，
  `cznlib` 的 `cznlib/`；按 `tscn/tres/scn/res/skel/atlas/png/webp`、动画（`anim/cfx/particle`）、
  视频、音效（`wav/ogg/mp3/flac`）统计。
- 共扫描 **4,424** 个源文件、**1,012,628,138** 字节（约 965.7 MiB）；按仓库：梅玲 1,181 文件 / 328,137,166 B，
  友纪 2,608 文件 / 633,505,676 B，cznlib 635 文件 / 50,985,296 B。
- 源文件按类型：image 1,650、resource 698、spine_atlas 558、spine_skeleton 556、scene 437、audio 407、
  animation 118；按角色/皮肤分组见 `asset_scan.md`（梅玲 `default`，友纪 `yuki/lin/chizuru` + 2 个顶层覆盖资源，
  cznlib `shared`）。
- 完全相同内容分组（先按大小分桶，仅对同大小候选计算 SHA-256）：**325 组、775 个文件、可浪费源字节
  84,300,559 B（约 80.4 MiB）**；同大小但内容不同的文件未误判。
- 三份已导出 PCK（`MeiLinMod-sts2/tmp/czn-115/package/mods/`）：`MeiLinMod.pck` 187,388,436 B（1,996 项）、
  `YukiMod.pck` 366,976,916 B（4,574 项）、`cznlib.pck` 38,506,244 B（1,160 项）。源文件字节、导出包字节与运行时
  显存是三套口径：PNG/WebP 头信息估算解码 RGBA 上限为 **4,568,829,016 B**（仅 `宽*高*4`，未计导入压缩/格式，
  不是实测显存，也不能当作加载后显存）。
- 引用扫描共分析 **7,936** 条静态引用（来源：场景/资源/脚本文本字面量、`.atlas` 页、`.import`、
  `.uid`、C# 常量/字面量/字符串插值、预热清单、PCK 目录虚拟索引）：found_source 7,362、directory_prefix 105、
  uid_resolved 131、unknown_uid_candidate 187、missing 8、missing_import_source 67、external_dependency 18、
  runtime_concat_candidate 44、runtime_prefix_candidate 4、export_internal_build_artifact 10、cross_pack 0、
  case_ambiguity 0。另有疑似无静态引用候选 420 个；源资源未出现在本仓库已导出 PCK 的候选 101 个。
- PCK 目录内 `.remap` 条目 26 条；源树 `.import` 3,250 个、`.uid` 56 个；预热清单 1 份
  （`cznlib/data/warmup.json`，40 项，全部存在）。
- 预热审计静态结论：梅玲/友纪/凛/千鹤各自使用自有预算预热器或皮肤预热器并只读取 `CznWarmup.Enabled` 作为总开关；
  三仓库内未检出 `CznWarmup.Register/RegisterCatalog` 调用方（gz 共享队列由工作区外 dahlia/Fei/arabella 注册）。
  优先可复验项为首次 UG/UX 同步回退、默认皮肤一次性预热与换肤不重置、凛地图预热未受 `CombatEffectsEnabled` 限制、
  千鹤重型 UG/UX 按需加载，以及 cznlib 队列按 path 不按 skin 建键（详见 `tmp/deveco-night/B/warmup_audit.md`）。

## 前十项证据

1. **梅玲 Spine 重复贴图占用最高**：`1027_skill_x_part_1.png` 在 3 个路径完全相同（2,153,857 B ×3），
   `1027_skill_x_part_1_b_01.png` 3 份（1,699,416 B ×3），分别来自 `spine/effect/generated/...`、`spine/skill/...`、
   `spine/ux/...`；仅这两组可回收 7,706,546 B。完整 325 组见 `asset_scan.json`。
2. **跨仓库完全相同资源存在**：如 `res://MeiLinMod/spine/idle/1027.png` 与 `res://YukiMod/spine/idle/1027.png`
   （2,505,399 B ×2）、`res://YukiMod/skins/lin/animations/czn_1018/effect/screen_fx_collapse_impulse_b.png` 与
   `res://cznlib/animations/common/effect/screen_fx_collapse_impulse_b.png`（2,236,117 B ×2）、
   `spine/q/1027.skel` 跨两仓库重复（1,743,820 B ×2）。仅列候选，未做任何合并。
3. **友纪死人立绘资源路径拼写缺失（确定性）**：`YukiModCode/Mechanics/CardHoldOverlay/YukiBattleDeadOverlay.cs:169`
   引用 `res://YukiMod/ArtWorks/modspine/deadcg/deadcg_chaos_yuki/deadcg_chaos_yuki_skel_date.tres`，
   实际文件为 `..._skel_data.tres`（`date` vs `data`）；已确认该 `.tres` 实际存在，故按缺失候选报告。
4. **梅玲 UX Spine 资源指向不存在的 `spine/ug/` 路径**：3 个 `.tres` 共 6 条确定性缺失：
   `res://MeiLinMod/spine/ux/{1027_skill_x_part_1,1027_skill_x_part_1_b_01,meirin_1027_skill_x_eff_2}/*.tres`
   分别引用 `res://MeiLinMod/spine/ug/<同名>.atlas|.skel`，但 `spine/ug/` 下不存在这三个目录；
   实际同名资源位于 `spine/ux/` 或 `spine/effect/generated/` 等位置（仅静态候选，未改路径）。
5. **旧 `.import` 指向已删除源文件 67 条**：其中 YukiMod 51 个、梅玲 16 个（如
   `res://YukiMod/images/card_portraits/1.png.import` → 源图缺失；梅玲 `res://MeiLinMod/images/powers/gen_xing.png.import`
   等）。`.import` 仍被源树保留并可能进入导出过滤检查，属可清理候选，本批未删除。
6. **外部/基座依赖 18 条**：主要为基座 `res://scenes/...`、`res://images/...`、`res://themes/...`
   （如 `defect_energy_counter.tscn`、`settings_tab.tscn`、`ui_atlas.sprites/...`、CJK 字体主题）及
   `res://Theresa/animations/cards/unique.tscn`（工作区外 Mod）等；未在三仓库/PCK 中找到，按外部依赖候选列出，
   未把它们误报为确定性缺失。
7. **运行时拼接/动态前缀 44 条 + 前缀候选 4 条**：集中在 C# 插值/前缀常量与 `ResourceLoader.ListDirectory`
   动态枚举（如千鹤 `VfxPreloader.cs:21-24` 的目录根、`CompositeVfxBuilder.cs:124/175`、
   `LinPresentationWarmup.cs:95` 的 `cutin_{i}`、`ChizuruAttackAnimator.cs:1363` 的 `attack_{index:D2}`）；
   已按运行时拼接候选单列，不当作缺失，也不当作“无引用”。
8. **疑似无静态引用 420 个**：按仓库/类型为 YukiMod resource 149 + scene 105 + animation 24、
   梅玲 animation 94 + scene 24 + resource 7、cznlib scene 16 + image 1；主要因动态目录枚举/
   配置驱动/皮肤选择在运行时决定路径。仅为候选，不能据此删除。
9. **导出过滤/未入包候选 101 个**：梅玲 99（其中 94 个 `animations/vfx` 的 `.particle`/`.cfx` 等、`newcard/**`、
   `vfx_configs/**` 等）、YukiMod 1、cznlib 1。`export_presets.cfg` 的 `exclude_filter` 明确排除
   `MeiLinMod/newcard/**` 等；其余需区分“运行时 JSON/配置读取而非 Godot 资源”与真正应入包资源，仅列候选。
10. **预热清单与 `.remap/.uid`**：`cznlib/data/warmup.json` 40 条资产路径全部在源树或 PCK 中存在；
    PCK 中 26 条 `.remap`（主要为 GDScript 编译重映射）；`.uid` 56 个，131 条 `uid://` 引用可解析到目标，
    187 条 UID 为外部/基座或未在源树登记的候选。无 TSCN/场景到其他 Mod PCK 的静态 `res://` 跨包引用
    （0 条；合成临时工程的跨包正常用例已由自测覆盖）。

## 工具与命令

```powershell
# 从 MeiLinMod-sts2 目录执行；输出全部只写 tmp/
python tools/cznlib/asset_audit.py all --out tmp/deveco-night/B
python tools/cznlib/warmup_audit.py --out tmp/deveco-night/B
python tools/cznlib/test_asset_audit.py

# 可配置根目录 / 包路径示例
python tools/cznlib/asset_audit.py scan --workspace <dir> \
  --root MeiLinMod-sts2=MeiLinMod:meilin:default --out <out-dir>
python tools/cznlib/asset_audit.py refs --workspace <dir> \
  --package cznlib=<path/to/cznlib.pck> --out <out-dir>
```

- `asset_audit.py scan`：只读遍历；按大小分桶后仅对同大小候选算 SHA-256；输出分组计数、源字节、最大文件、
  完全相同内容组、包大小与 PNG/WebP 解码估算；不写入源树。
- `asset_audit.py refs`：收集 `tscn/tres/res/gd/gdshader/json` 中 `res://`、`.atlas` 页、`.import`、`.uid`、
  C# 常量/字符串插值/简单拼接、warmup 清单与 PCK 虚拟目录；分类缺失、导入源缺失、外部依赖、运行时拼接、
  大小写疑点、跨包依赖、导出过滤/未入包与疑似无引用；PCK 目录使用 Godot 4 v2/v3 格式解析（含 `.remap` 统计）。
- `warmup_audit.py`：只读提取 216 个预热/请求/重置调用点与 21 个关键文件的门控/超时/重试静态信号。
- 自测 `test_asset_audit.py`：4 个用例全部通过（临时目录验证排除目录、大小分组后哈希、重复内容组、
  PNG 尺寸估算、PCK 解析、确定性缺失、陈旧 `.import`、大小写疑点、动态拼接、外部依赖、正常跨包依赖、
  warmup 清单缺项、未引用/未入包候选、CLI 输出）。

## 扫描排除范围、失败与限制

- 排除的开发/产物目录：`.git`、`.godot`、`.idea`、`.vs`、`.codex_tmp`、`.agents`、`bin`、`obj`、`tmp`、
  `tmpmods`、`packages`、`node_modules`、`tests`、`tools`、`docs`、`addons`、`outputs`、`logs`、`skills`、
  `__pycache__`。实际资源根之外的 `tmp/czn-115` 仅作为已导出 PCK 只读输入，不参与源文件计数。
- 失败/不可读文件：扫描与引用校验均 **0** 条失败（未遇到无权限/损坏导致跳过的文件）；warmup 清单 0 条缺项。
- 限制：静态扫描不能证明运行时路径（`ListDirectory`、字符串拼接、配置/皮肤选择、C# 反射/程序化生成）一定被使用
  或一定缺失；`unknown_uid` 未与基座安装逐一核对；PNG/WebP 解码字节只是估算，不是渲染器实测显存；
  `.import` 指向 `.godot/imported` 的目标只在 PCK 内做存在性辅助判断；B3 为源码静态对照，未实机采样。
- 本批未修改 `YukiMod` 与 `cznlib` 仓库文件；未改动游戏安装、运行时代码、素材或已有用户改动；未运行游戏安装/Mod 安装目标。
