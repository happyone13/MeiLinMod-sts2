# CZNLIB 运行时审计：重复实现、性能热点与 API 兼容（C 批）

日期：2027-01-01。范围：仅 C1–C4；未改运行时代码、素材、游戏安装或用户配置；`dahlia` 仅只读参照；未启动或覆盖游戏。三仓库分支均为 `feat/cznlib-combat-motion`，工作前基线：M `7697a471`、Y `1122bdc`、C `f7554d8`。

证据口径：本文的调用链、命中数、符号引用均为**静态检查**（`tools/cznlib/runtime_audit.py`）与现有单元测试/无头探针记录；**不是实机帧耗时或显存测量**。凡未实测的性能项均标注“待测”。

---

## 1. C1 共用实现对照

### 1.1 入口对照表（M = MeiLinMod-sts2，Y = YukiMod，C = cznlib）

| 能力 | 梅玲入口 | 友纪入口 | cznlib 对应 | 状态所有者 |
|---|---|---|---|---|
| 单次特效池 | `M:MeiLinModCode/Vfx/OneShotVfxPool.cs` (`RentForPlayback`, `Park`, `Return`) | `Y:YukiModCode/Mechanics/Vfx/OneShotVfxPool.cs` (`Rent`, `Return`) | `C:cznlibCode/Runtime/CznRuntime.cs` (`AcquirePooledVfx`/`ReleasePooledVfx`/`BindVfxFinished`, `CznPoolGenerations`) | 梅玲/友纪：各自静态 `ConditionalWeakTable<Node,...>`；cznlib：静态 `Active`/`Idle` 字典 + 代次表 |
| 首帧准备 | `M:.../Vfx/CinematicFirstDraw.cs` | `Y:.../Mechanics/Vfx/CinematicFirstDraw.cs` | 无（`OffscreenDraw` 是另一机制） | 无状态静态工具，由调用方 `isCurrent` 判定 |
| 预算后台预热 | `M:.../Vfx/MeiLinBudgetedScenePrewarmer.cs` | `Y:.../Mechanics/Vfx/YukiBudgetedScenePrewarmer.cs` | `C:cznlibCode/Warmup/CznWarmup.cs` + `WarmupQueue.cs` | 梅玲/友纪：各自静态 `Pending/InFlight/Known/Completed/Failed` 与 `SceneTree.ProcessFrame` 钩子；cznlib：`WarmupQueue` 实例 + `WarmupHost` 节点 |
| 战斗深预热 | `M:.../Vfx/MeiLinBattleVfxPrewarmer.cs` | `Y:.../Mechanics/Vfx/YukiBattleVfxPrewarmer.cs` | `C:Warmup/CznWarmup.cs`（`Request`/`Load`/离屏后端） | 梅玲/友纪：静态 `_generation` 代数；cznlib：队列租约/代次 |
| UG 演出 | `M:.../Vfx/MeiLinUgPresentation.cs:40` | `Y:.../Mechanics/Vfx/YukiUgPresentation.cs:40` | `C:cznlibCode/Presentation/CznPresentation.cs`（可选共享 cue） | 每张牌一次静态异步流程；静态 `_scene` 缓存；舞台节点 `room.AddChild` |
| UX 演出 | `M:.../Vfx/MeiLinUxPresentation.cs:62` | `Y:.../Mechanics/Vfx/YukiUxPresentation.cs:61` | 同上 | 同上；另含房间级 `PrefetchOpening` 节点 |
| 移动/归位 | `M:.../Vfx/MeiLinAttackMovementController.cs` | `Y:.../Mechanics/Animation/YukiMeleeTeleportAttackPatch.cs` | `C:cznlibCode/CombatMotion/CznCombatMotion.cs`、`CznCombatQueue.cs`、`CznImpactWait.cs`、`CznTargetAnchors.cs` | 梅玲：`ConditionalWeakTable<Creature, MovementSession>`；友纪：`ConditionalWeakTable<Creature, MeleeSession>`；凛：`LinCloseCombatMotion` 实例；千鹤：`ChizuruAnimationCoordinator` 静态锁/TCS |
| 皮肤注册 | 独立角色（自有 `CharacterModel`） | `Y:YukiSkinRegistry.cs` → `C:CznSkins.cs` | `C:cznlibCode/Skins/CznSkins.cs`、`CznCharacterReplacements.cs` | cznlib 持有档案偏好与替换路由；Yuki 持有皮肤定义/回调；dahlia 持有替换 provider |

### 1.2 逐组件共用行为与不可合并行为

**OneShotVfxPool（梅玲 vs 友纪）**
- 共用：`MaxIdlePerEffect = 2`；静态池 + 租约表；`Lease` 保存并恢复 `Transform/Modulate/SelfModulate/ZIndex/ZAsRelative/ProcessMode` 与可见性；`Generation` 递增，`IsCurrent(generation)` 拦截旧回调；`Connect` 绑定动画完成回调并在 `Return` 解绑；停止 GPU 粒子、隐藏并禁用节点；池耗尽 `QueueFree`。
- 梅玲特有：`RentForPlayback(home, parent, key, scene)`（`M:OneShotVfxPool.cs:146`）。播放父节点 `parent` 与归属/回收父节点 `home` 可不同；完成后若当前父节点不是 `home`，`CallDeferred` 延迟 `Park`（`:110`），`Park` 检查 `home`/父节点有效性和 `parent.GetParent() == _home` 后 `Reparent(home)` 再入空闲栈（`:113-139`）。`Return` 还会移除并 `QueueFree` 调用方后加的 `MeiLinFollowCreatureVfx` 子节点。
- 友纪特有：`Rent(parent, key, scene)`（`Y:OneShotVfxPool.cs:102`）始终留在原父节点；无跨父重挂、无延迟回收、无跟随子节点清理；`Begin` 恢复可见性前不检查实例有效；键不含动画名（梅玲键为 `scenePath|animationName`）。
- 不能直接合并：梅玲“命令节点下播放、房间容器归属回收”的语义依赖 `home/parent` 双父节点；友纪自定义运行时的父节点即生命周期所有者。直接套用任意一方都会改变另一方行为（梅玲失去命令节点绘制顺序，或友纪改变池归属/清理时机）。

**CinematicFirstDraw**
- 两份文件内容一致（31 行，仅命名空间不同：`M:.../CinematicFirstDraw.cs`、`Y:.../CinematicFirstDraw.cs`）。`prepare_first_draw` → 等两次 `FramePostDraw`（无头用 `ProcessFrame`）→ `finally` 始终 `reset_first_draw`，并检查节点树/代数。纯静态无状态，适合原样下沉 cznlib 公共工具（风险低，可后置）。

**BudgetedScenePrewarmer**
- 梅玲 286 行、友纪 339 行，同一骨架：`MaxInFlight=2`、`MaxClaimsPerFrame=1`、`MaxFrameBudgetMs=2.0`、`SlowFrameThresholdMs=33.3`、`LoadThreadedRequest`、慢帧跳过、空闲时解绑 `ProcessFrame`。
- 友纪扩展：`WorkItem(path, typeHint)`、`EnqueueResource`、`CancelAndResetPrefix`（按皮肤前缀取消并清 `Completed/Failed`）；梅玲仅 `PackedScene`、无按前缀取消。
- 状态各自全局静态、不共享：同一路径可能被两个 Mod 各自 `LoadThreadedRequest`（不重复提交取决于 Godot 资源缓存，待实测）。不能简单改成一个共享队列而不改生命周期；可下沉“带类型提示 + 可取消前缀”的参数化实现，或接入 `CznWarmup`（后者需要按 Mod 隔离租约，属 F3）。

**UG / UX 演出**
- 共用：条件门（战斗未结束、开关、角色匹配）、`CinematicFirstDraw.PrepareAsync`、目标排序取 visuals、按 `config.hit/total/elapsed` 逐帧等待并只在 hit 时刻回调一次 `onHit`、`finally` 调 `finish` 并 `QueueFree`。UX 另有 `PrefetchOpening`/`WaitForOpeningAsync`（100 ms 首帧预算，窗口已热/失败不多等帧）。
- 友纪扩展：`CznBenchmarkRuntime.BeginCinematic()` 采样；皮肤自定义运行时时短路交给 `YukiSkinRegistry.TryGetUgHandler/TryGetUxHandler`；UG 友纪在未触发 hit 且战斗未结束时补 `onHit(false)`，梅玲无此补发；梅玲多 `MeiLinPresentation.BeginCinematic` 抢占与 `MeiLinBattleAnimationService.ClearPendingContext`。
- 不能合并：角色专属设置页/音频服务/皮肤回调/抢占语义不同；且演出编排与伤害结算归角色。可共用“演出舞台等待/首帧/清理”小工具（现已有 `CinematicFirstDraw`），不建议整段合并。
- 两份 `_scene` 静态缓存只赋值不清空（`M:MeiLinUgPresentation.cs:20/37/74`、`:MeiLinUxPresentation.cs:36/59/96`，Y 对应），切房/重登不会释放；是否造成旧包资源滞留属待测（见 C2）。

**移动控制器与皮肤独立分支**
- 梅玲（`MeiLinAttackMovementController.cs`）：`MovementSession`（`:40`）按 Creature 缓存；`OnCardPlaying/OnAttackStarting` 触发；`WaitForReturnAsync`（`:395`）只延后归位当队列里有**同一角色攻击牌**（`ShouldDeferReturnForQueuedAttack` `:724` → `CznCombatQueue.ShouldDeferReturn` 仅 `LocalAttack`）；有快速模式缩放、位置锁、版本号、`RestoreAndReset`；`FastMode.Instant` 直接跳过。
- 友纪（`YukiMeleeTeleportAttackPatch.cs`）：`MeleeSession`（`:49`）含 `CznImpactWait`（`:59`）与请求 id；事件轨（`StartEndWatcher`、`StartVanillaTeleportWatcher`、`StartVanillaEndWatcher`）与计时回退（`StartReadyFallbackByTime:1112`）并行，`StartPositionLock:1872` 用 `HoldPositionAsync`；位置计算用 `CznTargetAnchors` + `ApproachPosition`。不能合并为梅玲的单攻击续接。
- 凛（`YukiModCode/Skins/Lin/Vfx/LinCloseCombatMotion.cs`）：实例化包装 `LinCreatureVisuals`，`_owner` + `_generation` 归属（`:13-14`），`BlinkAsync(..., localDestination: returning)`（`:42-45`）归位用**父节点局部坐标**，并挂自定义步进特效与诊断 trace；`Cancel(owner)` 只有匹配 owner 才取消。不能套用梅玲/友纪的全局坐标方案。
- 千鹤（`ChizuruAnimationCoordinator.cs`）：`CznCombatQueue.ClassifyReady`（`:120`）允许 `LocalAttack or LocalSkill or LocalPower` 全部衔接；`WaitForReturnAsync(0.35f, 0.05f, ..., seconds => Task.Delay(...))`（`:421-422`）轮询 + `Task.Delay(100)` 二次检查（`:106`）；另有自身动画完成 TCS/锁与 `FinishingType` 抢占。不能套用梅玲仅攻击续接或友纪事件回退。
- 可下沉的仅剩“会话/抢占/归位”通用部件：cznlib 已提供 `CznCombatMotion`、`CznCombatQueue`、`CznImpactWait`、`CznPresentationLock`；四角色仍保留各自触发、目标选择、结算与皮肤语义。

### 1.3 梅玲 `RentForPlayback` 的归属节点与播放父节点（专项核实）

- `MeiLinCommandVfxCoordinator.cs:68-69`：每次命令创建临时 `root = new Node2D { Name = "MeiLinCommandVfx_..." }`，挂到 `room.CombatVfxContainer`。
- `:526-528`：`reuseInRoom` 为真时调用 `MeiLinVfxHelper.PlayCommandComposite(effect.ScenePath, root, ...)`；否则 `PlayComposite(..., root, ...)`（父=root、home=root）。
- `MeiLinVfxHelper.cs:78-86`：`PlayCommandComposite` 校验 `commandRoot` 在树内且有父节点 `roomContainer`，然后调用 `PlayCompositeInternal(scenePath, commandRoot, roomContainer, ...)`，即 **播放父节点 = `commandRoot`（命令临时根），归属/回收父节点 = `roomContainer`（`room.CombatVfxContainer`）**。
- `MeiLinVfxHelper.cs:103` → `OneShotVfxPool.RentForPlayback(home, parent, ...)`；空闲实例从房间容器取出并 `Reparent(commandRoot)` 播放；完成后 `Park` 再 `Reparent(roomContainer)` 回池；若命令根已不在房间容器下或重挂失败则 `QueueFree` 兜底。结论：归属节点与播放父节点确实不同，且依赖 `parent.GetParent() == home` 这一层关系；这是不能直接用友纪/cznlib 同父池替换梅玲实现的根本原因。

### 1.4 适合下沉的最小接口、迁移顺序与回退

1. **低风险先下沉**：`CinematicFirstDraw`（纯函数/静态，签名 `PrepareAsync(Node, Func<bool>)`）→ cznlib 公共工具；两处调用点替换后保留旧文件转发或一步切换，回退为恢复旧命名空间引用。
2. **中风险**：特效租约接口提案（不先改默认开关）：`Rent(home?, parent, key, scene)`、`Generation`、`IsCurrent`、`Connect(Spine, Callable)`、`Return`；内部可包裹现有池或 `CznRuntime` 的 `AcquirePooledVfx/ReleasePooledVfx/BindVfxFinished`。先在友纪单效果试点（同父、代次、Spine/粒子重置已由 cznlib 测试覆盖），再评估梅玲命令父节点；回退按效果开关切回旧池。
3. **需实机后评估**：预算预热参数化（类型提示 + 取消前缀）或接入 `CznWarmup`，以及 UG/UX 公共舞台。不得在无实测前改默认开关/资源路径/伤害时机。
4. 移动会话不做整段下沉；“角色负责编排与结算、cznlib 只提供运动/队列/等待原语”的边界保持不变。

---

## 2. C2 性能热点清单（静态命中，非帧耗时）

### 2.1 静态统计（`runtime_audit.py hotspots`）

| 仓库 | 总命中 | 同步加载 | 实例化 | QueueFree | 反射 | 逐帧体分配启发 | 延时/异步等待 | 信号/事件 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| MeiLinMod-sts2 | 186 | 16 | 18 | 21 | 76 | 9 | 39 | 7 |
| YukiMod | 635 | 58 | 73 | 76 | 166 | 5 | 198 | 59 |
| cznlib | 269 | 32 | 22 | 35 | 100 | 2 | 12 | 66 |

按生命周期阶段（同一命中只归一个主阶段）：

| 仓库 | 启动/菜单 | 局/房间 | 每场战斗 | 每卡/演出 | 每击/移动 | 特效 | 逐帧 | 其他 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| MeiLinMod-sts2 | 30 | 2 | 10 | 13 | 16 | 42 | 17 | 56 |
| YukiMod | 18 | 24 | 22 | 178 | 123 | 94 | 33 | 143 |
| cznlib | 5 | 22 | 2 | 88 | 8 | 8 | 15 | 129 |

三仓库阶段合计分别与总数一致：梅玲 186、友纪 635、cznlib 269（cznlib：启动 5 / 局 22 / 每场 2 / 每卡 88 / 每击 8 / 特效 8 / 逐帧 15 / 其他 129）。

说明：
- 反射命中包含 Harmony/`AccessTools` 补丁声明与启动期扫描，不等于每帧反射；延时/等待命中包含 `Task.Delay`（友纪 107 条，集中在千鹤动画序列等待）与 `ToSignal/CustomScaledWait`。
- 逐帧启发式会命中 `new Vector2`/`new Color`/`new WarmupFrameState` 等**值类型**构造，C# 下不是堆分配；仅作定位线索，不作为 GC 结论。`WarmupHost.cs:46` 的 `WarmupFrameState` 为 `readonly record struct`（`WarmupGate.cs:5`），不是堆分配。
- 命中高不等于慢；须用实机帧耗时/绘制定量，见 2.3 验证指标。

### 2.2 候选热点（文件、符号、触发、后果、验证指标）

| 候选 | 文件:行 / 符号 | 触发与阶段 | 可观察后果（假设） | 验证指标 |
|---|---|---|---|---|
| 千鹤技能/攻击序列等待与同步加载 | `YukiModCode/Skins/Chizuru/Services/ChizuruSkillAnimator.cs`（65 命中，`Task.Delay` 多处如 :225/:242/:288）、`ChizuruAttackAnimator.cs`（44 命中，`InstantiateVfx:1209` 同步 `ResourceLoader.Load`）、`Timeline/UxTimeline.cs`（61 命中，`PlayCutinWebpAsync:861` 多帧同步加载） | 千鹤每卡/每击/首次 UX | 首次演出卡顿、等待漂移；动画计时与结算耦合风险 | 首次 UG/UX 最大帧耗时、连击 P99、切房后缓存与节点计数 |
| 千鹤轮询等待 | `ChizuruAnimationCoordinator.cs:106/234/296/411`（`Task.Delay(100)`/`Task.Delay(1)`/`Task.Delay(50)`） | 每卡结束、连击衔接 | 主线程外的等待与动画锁交错；延迟抖动 | 同一角色连续出牌/其他玩家交错时总时长、取消次数 |
| 友纪普攻遥测/事件回退路径 | `YukiMeleeTeleportAttackPatch.cs`（31 命中，`Sessions` 事件/计时双轨、`StartPositionLock:1872`、`async void` 多个） | 每击/连击 | 事件与计时双触发竞争/多余等待（现有 `CznImpactWait` 隔离请求 id）；`async void` 异常风险 | 命中等待超时率、`ImpactWait` 旧请求丢弃、切房/死亡复活中断 |
| 梅玲命令特效与移动 | `MeiLinCommandVfxCoordinator.cs`（28 命中，含 12 延时等待、13 反射/`GetMethod`）、`MeiLinVfxHelper.cs`（14 命中，`GetOrLoadScene:133` 同步加载、`CollectNodes`/LINQ） | 每卡/每击；命令特效首次加载 | 首次命令特效同步加载；每条命令创建/回收节点 | 命令特效首次帧耗时、池命中率（`OneShotVfxPool` 空闲栈）、命令结束延迟帧 |
| 梅玲/友纪 UG/UX 舞台 | `MeiLinUgPresentation.cs:74`/`MeiLinUxPresentation.cs:96`/`YukiUgPresentation.cs:72`/`YukiUxPresentation.cs:93`（`_scene ??= ResourceLoader.Load`）；`PrefetchOpening` 同步 `GDScript` 加载 | 每卡首次；UX 首帧 | 未预热时首张牌同步加载舞台/开局脚本；静态 `_scene` 不随退局清理 | 首次 UG 与 UX 分开的 `CznBenchmark` 最大帧耗时；退局后舞台/缓存引用 |
| 动态卡面/牌框 | `M:Patches/CardSpinePortraitPatch.cs:322`（`GD.Load`）、`Y:Patches/YukiCardSpinePortraitPatch.cs:423`、`Y:Patches/YukiCardCustomFramePatch.cs:1350`、`cznlib/scenes/cards/CznCardSkinFace.cs`（12 命中，`GD.Load` 材质/纹理） | 选角/卡面预览/换肤 | 选角或卡面渲染时同步加载与反射；换肤后旧缓存 | 选角首帧、卡面打开耗时、换肤后缓存命中/节点数 |
| cznlib cue 演出 | `cznlibCode/Presentation/CznPresentation.cs`（18 命中，`TryPlay` 每次解析 JSON、枚举分配 `List<CznCueAction>`、`CznWarmup.Load`）、`CznCuePlayer.cs:72/137`（`_Process`、`DispatchDue` LINQ/字典分配）、`CznCuePlayer.cs:108/148` 池释放/获取 | 每卡/每击（显式启用 cue 时） | 每次 cue 的临时分配；每帧 `_Process` 轮询；未启用池时 `Instantiate`+`QueueFree` | 10k 次 cue 分配剖面、每帧 `_Process` 时间、`ActiveCount`/`IdleVfxCount` 退局归零 |
| cznlib 预热宿主 | `cznlibCode/Warmup/WarmupHost.cs:46`（每帧构造 `WarmupFrameState` struct）、`WarmupQueue.cs:174`（按需回退同步 `ResourceLoader.Load`） | 全局常驻/按需 | `_Process` 调用的引擎查询数量（`IsInstanceValid`/`GetTree` 等）；按需回退会阻塞当前帧 | 采样 `WarmupHost._Process` 耗时；同步回退次数 |
| 选角 UI 逐帧/同步 | `cznlibCode/SelectUi/CznCardScrollController.cs:309`（`_Process` 分配 `Vector2` 值类型）、`CznSelectScenes.cs:12`（每次 `GD.Load...Instantiate`）、`CznSelectBackground.cs:99`（`GD.Load<PackedScene>().Instantiate`） | 选角菜单/切皮肤 | 选角交互时的同步加载与节点重建 | 选角互动帧耗时、切肤后节点/纹理释放 |
| 姿态特效逐帧（值类型） | `M:GodotScripts/StanceVfx/MeiLinCalmFrostStreakSpawner.cs:86/99/110`、`MeiLinWrathActivationBurst.cs`、`MeiLinWrathGlowSparkSpawner.cs`、`Y:YukiModCode/StanceVfx/YukiBlackCloudStreakSpawner.cs:100/113/124`、`Y:ChizuruPowerAnimator.cs:392` | 常驻/持续发射 | 这些命中是 `Vector2`/`Color` 值类型，不直接产生 GC；真正风险在持久发射器数量（历史上限 1,200/1,500 每分钟见 20261114 报告） | 保持姿势 1 分钟/切换 20 次后节点与帧耗时 |
| 友纪死斗/战前覆盖缓存 | `YukiBattleDeadOverlay.cs:135/188`、`YukiBattleReadyOverlay.cs:99`（同步加载静态 `_cachedScene`） | 退局/开局一次性 | 首次进入战斗/死亡覆盖同步加载；缓存是否跨局保留待测 | 退局后重登/换肤后的资源驻留与加载次数 |

### 2.3 生命周期与失效核对（C2 要求）

- **切房**：梅玲命令根挂在 `room.CombatVfxContainer`，房间退出时 `_home` 失效；`Park` 会检查 `_home` 有效性并 `QueueFree`（`M:OneShotVfxPool.cs:119-123`），池键随房间节点回收。友纪池键为父节点、实例留在父节点；父节点退场时旧空闲栈由下一次 `Rent` 检查 `IsInstanceValid/IsQueuedForDeletion` 丢弃（`Y:OneShotVfxPool.cs:106-111`），但旧栈引用会保留到父节点被回收。cznlib `CznRuntime.BeginNewRun/EndRun` 清 `Run` 作用域场景与活动/空闲池（`CznRuntime.cs:44/55/245`）。待实测：切房瞬间 `ActiveVfxCount/IdleVfxCount` 与 `OneShotVfxPool` 租约代数。
- **重登/切档**：cznlib `CznCharacterReplacements` 订阅 `ProfileDataInvalidatedEvent` 置 `_profileReady=false`，`ProfileDataReadyEvent` 重载偏好并 `RestoreStandaloneChoices`（`CznCharacterReplacements.cs:34-45`）；`CznSkins.RestoreStandaloneChoice` 临时回退不覆盖已存偏好（`CznSkins.cs:142-168`）。梅玲/友纪舞台 `_scene` 与战前覆盖 `_cachedScene` 为静态字段，未见退局清空；待实测多档切换后是否复用旧资源。
- **换肤**：友纪 `YukiSkinRegistry` 通过 `CznSkins` 路由，`OnActivated` 回调失败会回滚 `_activeSkin`（`YukiSkinRegistry.cs:365-384`）；千鹤 `ReleaseRunCaches` 在退出运行时清理其静态缓存（`ChizuruSkin.cs:103-124`），`TrackRunExit` 绑定 `TreeExiting`；凛/千鹤皮肤切换是否清理全部静态缓存待实测。
- **对象复用**：梅玲代次在 `Lease.Begin` 递增；迟到的动画完成回调通过 `IsCurrent(generation)` 丢弃。cznlib 用 `CznPoolGenerations`，`ReleasePooledVfx`/`BindVfxFinished` 支持 `expectedGeneration`，旧代次释放返回 false（`CznRuntime.cs:155/197`）。友纪 `OneShotVfxPool` 同为代次保护；`ChaosOneShotVfx.PlaySpineOneShot` 缺动画时先 `Return(generation)`（`ChaosOneShotVfx.cs:91-97`）。
- **跨帧失效**：`MeiLinVfxHelper.StartAfter/AutoCompleteAfter` 用 `SceneTreeTimer` + `ToSignal`，await 后只检查节点有效再 `action()`，但 `CompleteCondition` 内仍用 `IsCurrent()`/`lease.Return`；若等待期间池被清空，代次检查会拦住错误回收。cznlib `CznCuePlayer._Process` 与 `_ExitTree` 都走 `Finish`（幂等），`DispatchDue` 会校验锚点有效性（`CznCuePlayer.cs:72-123`）。`CznRuntime.ClearVfx` 使用 `Active.ToArray()` 后逐个代次释放，避免枚举中修改。

---

## 3. C3 API 兼容性审计

### 3.1 cznlib 公开面与外部引用核对（静态）

- 解析到 cznlib 公开类型 **140** 个（`cznlibCode` + `cznlib/scenes`），含公开枚举与成员；报告原表见 `tmp/deveco-night/C/compat.json`。
- 现存公开枚举值（要求保留原有值；仅 `CznSkinStatus` 历史新增 `MissingResources`，旧值顺序保留）：
  - `CznAssetScope`: Run, Persistent
  - `CznBackgroundKind`: Portrait, Video, Lobby
  - `CznCue`: CommonHeal, Shield, StrongShield, ShieldHitPlayer, ShieldBreakPlayer, ShieldHitEnemy, ShieldBreakEnemy, EnemyShield, EnemyShieldStrong, DebuffImmune, Stun, Stealth, Taunt, ShieldBlocked, Poison, StunAlternate, Heal, HealSafety, Buff, Debuff, Damaged, Crack, PoisonIn, PoisonOut, DashPlayerMove, DashPlayerArrive, DashTargetMove, DashTargetArrive
  - `CznDebugChannel`: Performance, Presentation, CardPlay, Spine, Audio, Resources
  - `CznLiveBubbleDirection`: Top, TopRight, Right, BottomRight, Bottom, BottomLeft, Left, TopLeft
  - `CznPresentationStage`: Idle, Standby, Card, Action, Cinematic, Death
  - `CznQueuedActionKind`: None, LocalAttack, OtherPlayer, Unknown, LocalSkill, LocalPower
  - `CznRig`: Body, Back, Preview, Lobby
  - `CznSelectCancelAction`: PassThroughToVanilla, CloseResetConfirm, CloseSettingsModal, CloseSkinModal, CloseCardSkinModal, CloseAppearanceModal
  - `CznSelectModalKind`: None, Skin, CardSkin, Settings, Appearance
  - `CznSfxMask`: None, Attack, EnemyHit；`CznVfxMask`: None, Attacker, Hit, Area, HitSpark, Skill, Power
  - `CznSkinStatus`: Equipped, Available, PreviewOnly, RestartRequired, ManagedExternally, MissingResources
  - `CznTriggerResult`: Native, Handled, Suppressed；`PmaResolutionKind`: Apply, NoOp, Diagnostic；`WarmupStage`: Menu, Essential, Common, Cinematic, Cutin；卡面枚举见 JSON
- 外部符号解析：友纪引用 cznlib 符号（含 `CznCombatMotion`/`CznImpactWait`/`CznCombatQueue`/`CznTargetAnchors`/`CznRuntime`/`CznSkins`/`CznWarmup.Enabled`/`CznBenchmarkRuntime` 等）**0 未解析**；dahlia 引用（`CznCharacterReplacements`、`CznSkins`、`CznCutin.OpeningFrames`、`CznSpineBatcher` 各方法、`CznAudioService.PlayOn/StopAllForMod`、`CznWarmup.Load/RefreshMenu`、卡面枚举等）**0 未解析**。
- 重载保留：`CznRuntime.AcquirePooledVfx` 现有 2 参数/4 参数重载与 `ReleasePooledVfx`/`BindVfxFinished` 带/不带 `expectedGeneration` 重载共存（`CznRuntime.cs:112/115/152/155/194/197`）；`CznSkins.TryEquip` 现有带/不带 `persist` 重载（`CznSkins.cs:294/297`）。禁止批量替换。

### 3.2 调用方与注册回调核对

- **dahlia（只读参照）**：`dahliaCode/Entry.cs:42` 调 `CznCharacterReplacements.Register(CreateCznSkinProvider(), Skin.DahliaDefectAssets.CznProfile)`；异常时回退到旧 RitsuLib `CharacterAssetReplacement`（`:54-63`）；外部换肤管理器存在时仅旧式外观路由（`:44-52`）；订阅 `ModsLoadedEvent`/`ProfileDataReadyEvent` 同步偏好（`:64-65`）；使用 `CznLocalizationCatalog` 与 `CznSkinBackground`（Portrait/Video/Lobby）。
- **友纪外部皮肤契约**：`YukiSkinRegistry` 仍使用 `YUKIMOD_EXTERNAL_SKINS_V1`、`YUKIMOD_SKIN_REGISTER_CALLBACK_V1`、`YUKIMOD_ACTIVE_SKIN_ID_V1`（`YukiSkinRegistry.cs:25-27`），通过 `AppDomain.CurrentDomain.SetData` 暴露回调与外部描述符字典；描述符读取的 17 个键全部存在（display_name、get_display_name、visuals_path、merchant_anim_path、rest_site_anim_path、character_select_bg_path、icon_path、icon_texture_path、map_marker_path、uses_custom_combat_runtime、uses_custom_audio、create_animator、play_ug_async、play_ux_async、on_select_bg_hidden、on_activated、on_preload_combat），无缺失键。
- **两角色清单（YukiMod 内置）**：`lin` 与 `chizuru` 均以 `YukiSkinDefinition` 注册为 `UsesCustomCombatRuntime=true`，走 `YukiSkinRegistry`→`CznSkins` 独立角色 provider（`lin/Characters/LinSkin.cs`、`Chizuru/Character/ChizuruSkin.cs:118-138`）；未发现旧前置开关式的独立 `ModInitializer`/重复 `Harmony.PatchAll`（`lin/Entry.cs` 注释已改为内置可选皮肤）。

### 3.3 程序集依赖、偏好键、缺资源回退

- 依赖：`YukiMod.csproj`/`MeiLinMod.csproj` 均通过 `ProjectReference ../cznlib/cznlib.csproj`（`Private=false`，传递关闭），`STS2.RitsuLib` 0.6.26；`cznlib.csproj` 引用 `addons/SpineCSharp/SpineCSharp.csproj` 并产出 `CznLib.SpineCSharp.dll`；`cznlib.json` 声明 `extra_dlls` 与 RitsuLib 0.6.26；`YukiMod.json`/`MeiLinMod.json` 声明 cznlib `min_version 1.1.0`、游戏 `v0.115.0`。
- **发现（需人工确认，不在本批改清单中）**：`dahlia/dahlia.json` 依赖 cznlib 写的是 `"version": "0.1.0"`（而代码使用 1.1.0 才提供的 `CznSkinProvider`/`CznCharacterReplacements`/`CznSpineBatcher`/`CznWarmup` 等公开面）。实际构建用项目引用，但安装清单可能允许旧 cznlib 共装导致运行时缺类型/方法；建议后续将 dahlia 清单对齐到 1.1.0（dahlia 为只读参照，本批未改）。
- 偏好键：cznlib 通过 RitsuLib 数据存储键 `appearances` → 文件 `appearances.json`（`CznCharacterReplacements.cs:17/32`），模型 `SelectedModByCharacter`、`SelectedSkinByProvider`（`characterId:modId`）、`SelectedBackgroundBySkin`（`characterId:modId:skinId`），以及 `MapLegacyDahliaIndex`（1→`alt`，其余→`default`）。dahlia 旧索引兼容迁移入口保留。
- 缺资源回退：`CznSkins.HasRequiredResources` 校验 `SkeletonPath/PortraitPath/RequiredPaths/Backgrounds.ScenePath`（`CznSkins.cs:101-116`）；不可用/预览时 `RestoreStandaloneChoice` 回落可用皮肤且不覆盖已存偏好（`:142-168`）；`CznCharacterReplacements.FinishRegistration` 对缺失资源的 provider 打警告并跳过（`:91-125`）；友纪 `PublishSkins` 把各路径并入 `RequiredPaths`（`YukiSkinRegistry.cs:334-350`），缺资源由 cznlib 回退；友纪 `YukiBattleDeadOverlay` 已核实优先解析包内 `_skel_data.tres`，旧拼写仅供回退。

### 3.4 旧前置开关 / 0.114 构建入口 / 历史文档单列

- 当前构建入口只支持 115：`MeiLinMod.csproj`/`YukiMod.csproj` 默认 `Sts2TargetVersion=115`，`Sts2TargetVersion != 115` 直接报错；`DefineConstants` 仅 `STS2_115`；未发现 `Sts2Path114`/`STS2_114` 编译分支（`MeiLinMod.Tests/MigrationDependencyTests.cs:72` 也断言不存在）。`cznlib.csproj`/`dahlia.csproj` 无多版本前置开关。
- `tools/build_testthespire_113.ps1` 仍在 M/Y 中存在（旧 113 重建脚本，保留未用），`build_testthespire_115.ps1` 为当前；**无 `build_testthespire_114.ps1`**。未发现 0.114 构建入口。
- 历史文档单列（不视为当前入口）：`MeiLinMod-sts2/docs/meilin-0.113-compatibility-audit.zh-CN.md`、`meilin-0.114-compatibility-audit.zh-CN.md`、`YukiMod/docs/yuki-0.113-compatibility-audit.zh-CN.md`、`yuki-0.114-compatibility-audit.zh-CN.md`。
- 遗留跟踪文件：`YukiMod/tmpmods/YukiMod/YukiMod.json`（`min_game_version: v0.114.0`）与 `YukiMod/tmpmods/YukiMod.pre-115.20261211-114230-221.dll.bak` 已被仓库跟踪（历史残留，非当前构建产物）；本批未删除或改动，建议后续单独清理。
- 环境变量开关（当前代码）：`CZN_DISABLE_WARMUP`、`CZN_DISABLE_SPINE_BATCH`、`DAHLIA_DISABLE_SPINE_BATCH`（旧兼容）、`CZNLIB_WARMUP/CZNLIB_SPINE_BATCH/CZNLIB_BENCHMARK`（诊断设置）、`YUKIMOD_*` 业务/皮肤键。

---

## 4. C4 汇总与排序（正确性 / 证据强度 / 改动风险）

### 4.1 按风险与证据排序

1. **正确性 + 清单兼容（中风险，静态证据确定）**：`dahlia.json` cznlib 版本门槛 `0.1.0` 与实际使用的 1.1.0 API 不匹配；建议人工确认后对齐。另：`YukiMod/tmpmods/` 中 0.114 清单/二进制被跟踪，属仓库卫生风险。
2. **正确性（中低风险，静态证据确定）**：梅玲命令特效 `home/parent` 双父节点语义（`MeiLinVfxHelper.cs:78-103` + `MeiLinCommandVfxCoordinator.cs:68-69/526`）与友纪同父池/`CznRuntime` 不同；统一池前必须先隔离验证跨父 `Park`、命令根退场、代次回收，否则会破坏绘制顺序或产生 `QueueFree` 兜底丢特效。
3. **性能（证据中等，均待实测）**：千鹤 `ChizuruSkillAnimator`/`ChizuruAttackAnimator`/`UxTimeline` 的同步加载、多 `Task.Delay` 与大量节点创建/释放；友纪事件+计时双轨 `YukiMeleeTeleportAttackPatch`；梅玲命令特效/动态卡面首次同步加载；cznlib cue 每次 `TryPlay` 的 JSON/列表分配与未开池路径。
4. **性能（证据弱/疑似）**：UG/UX 静态 `_scene` 与战前覆盖静态缓存不随退局清理（资源驻留待测）；`CznRuntime` 池上限（每桶 8、全局 64）与 `WarmupQueue` 限额（64 场景/128 MiB）；姿态特效值类型命中（非堆分配，需实测发射器规模）。

### 4.2 入口对照表（M / Y / C）

| 项 | M（梅玲） | Y（友纪，含皮肤） | C（cznlib） | 首选试点建议 |
|---|---|---|---|---|
| 特效实例池 | `M:OneShotVfxPool.RentForPlayback` | `Y:OneShotVfxPool.Rent`；`Y:ChaosOneShotVfx.PlaySpineOneShot` | `C:CznRuntime.AcquirePooledVfx/ReleasePooledVfx` | 先在友纪单效果接入 `CznRuntime` 同父池（保留代次/信号/粒子重置），验证通过后再评估梅玲命令父节点 |
| 首帧 | `CinematicFirstDraw` | `CinematicFirstDraw` | 无 | 直接下沉 cznlib（低风险） |
| 预算预热 | `MeiLinBudgetedScenePrewarmer` | `YukiBudgetedScenePrewarmer`（含类型提示/取消前缀） | `CznWarmup/WarmupQueue` | 先以静态/无头验证“按前缀取消 + 重复请求合并”，实机后再考虑共享调度（F3） |
| UG/UX | `MeiLinUg/UxPresentation` | `YukiUg/UxPresentation` + 皮肤 handler | `CznPresentation`（可选 cue） | 共用 `CinematicFirstDraw` + 首次 UG/UX 分开采样（A4/B3 基线） |
| 移动 | `MeiLinAttackMovementController` | `YukiMeleeTeleportAttackPatch`、`LinCloseCombatMotion`、`ChizuruAnimationCoordinator` | `CznCombatMotion/Queue/ImpactWait/TargetAnchors` | 保留 cznlib 原语；优先实测千鹤轮询与友纪双轨命中 |
| 皮肤 API | 独立角色 | `YukiSkinRegistry` + `lin/chizuru` | `CznSkins/CznCharacterReplacements` | 复核 dahlia 清单版本门槛与缺资源回退 |

### 4.3 诊断环境与实测分栏

- **诊断/静态环境（本批）**：`runtime_audit.py` 输出 `tmp/deveco-night/C/hotspots.json`、`compat.json`、`runtime_audit_data.md`；工具自测 6 项通过；`dotnet test cznlib.Tests` 132 通过（与 A 批基线一致，无回归）。静态引用解析证明友纪/dahlia 当前引用的 cznlib 符号都存在。
- **实测结果**：本批未运行游戏，无新的实机帧耗时/显存/加载时长数据；现有实测数据仅见 `cznlib/docs/zh-cn/guide/performance.md` 与 `MeiLinMod-sts2/docs/presentation-performance-20261114*.md/20261120*.md` 的历史样本（不可当作本分支新数据）。
- **无法证实的性能问题（待测）**：唯一/首次 UG/UX 最大帧耗时、连击 P99 与全体帧 P99、切房/重登/换肤后的节点与显存、各静态缓存是否跨局残留、`Task.Delay` 轮询对总演出时长的影响、cue 每次分配对帧耗时的影响、两个 Mod 是否重复提交同一路径加载。

---

## 5. 工具、命令与产物

- 新工具：`MeiLinMod-sts2/tools/cznlib/runtime_audit.py`（只读静态审计，支持 `hotspots`/`compat`/`all`，可配置 `--workspace/--out/--format`；不启动游戏、不改文件）。
- 自测：`MeiLinMod-sts2/tools/cznlib/test_runtime_audit.py`（6 个用例，临时工作区验证分类、排除目录、公开面/枚举、描述符键、未解析外部符号与版本开关）。
- 命令与退出码（均在 `MeiLinMod-sts2` 执行）：
  - `python tools/cznlib/runtime_audit.py all --out tmp/deveco-night/C` → 0
  - `python tools/cznlib/test_runtime_audit.py` → 0（6 tests OK）
  - `dotnet test ../cznlib/tests/cznlib.Tests/cznlib.Tests.csproj -p:RunPckExport=false -p:CopyModOnBuild=false -p:RitsuLibAutoCopy=false -p:NuGetAudit=false` → 0（132 通过）
- 产物（相对 `MeiLinMod-sts2/`）：
  - `docs/CZNLIB_RUNTIME_AUDIT.md`（本报告，提交）
  - `tools/cznlib/runtime_audit.py`、`tools/cznlib/test_runtime_audit.py`（提交）
  - `tmp/deveco-night/C/hotspots.json`、`compat.json`、`runtime_audit_data.md`（本地证据，不入库）
  - `tmp/deveco-night/C/result.md`（本批小结，不入库）
- 限制：热点计数为文件级正则与简单方法作用域启发，可能把值类型构造、Harmony 声明、字符串/注释过滤后的同形词计入或漏计；API 面为文本解析，未替代完整编译/反射签名校验（当前 cznlib 单测与项目引用编译已通过 132 项）；无游戏运行数据；跨包/外部皮肤运行时行为仍需实机。

## 6. 未做与阻塞

- 未改任何运行时 C#/资源/默认开关/游戏安装/用户配置；未修改 `cznlib`、`YukiMod`、`dahlia`。
- 未做实机性能测量、未跑 Godot 探针、未导出 PCK（C 批仅静态审计与报告；实机项列第 4.3 节待测）。
- 发现的 dahlia 清单版本门槛与 YukiMod `tmpmods/` 历史跟踪文件仅记录为候选，待人工确认后另行处理。
