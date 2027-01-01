# 角色 Mod 接入 cznlib

三个仓库使用 `feat/cznlib-combat-motion`。梅玲基于 `public_beta` 的 `ef901af5` 及 0.115 提交 `bb9b3d7a`，友纪从 `feat/lin-skin` 的 `bc6a634` 接入，cznlib 从 `master` 的 `63545af` 开始。Dahlia `08d9278` 仅作兼容性参考。

作者已实测 1.5.0 整合包，未发现明显问题。当前工作按[全面接入计划](CZNLIB_FULL_INTEGRATION.md)推进。[DevEco 任务单](CZNLIB_DEVECO_NIGHT.md)保留 A 至 F 阶段历史。

## 梅玲 0.5.1 动画补丁

- [x] G6 已复现并修复多位梅玲争用同一攻击段数和目标。独立回归四组通过，实机双人交错待测。前置保持 1.6.0，友纪保持 0.3.0。

## 1.6.0 卡面统一

- [x] 梅玲 0.5.0、友纪 0.3.0 强制依赖 cznlib 1.6.0。删除 15 个角色卡面补丁。全部 222 个具体模型在内容注册时提供卡面，含 21 份动态场景。原版、档案和外部异画继续由前置管理。
- [x] 两角色测试工程编译通过。前置 187 项单测通过。独立 Godot 无头和 OpenGL 均检查了图像加载、动态播放、隐藏暂停、恢复、开关和回收。1.5.1 的 2,412 条公开与受保护签名全部保留。
- [ ] 跑实机卡面回归及[攻击牌逐张验收](CZNLIB_ATTACK_CHECKLIST.md)。检查角色切换、异画、升级、费用 X 和 0、卡牌复用、普通与特殊演出的衔接。

## 1.5.1 接入验证与下一步

小修递增末位，例如 `1.5.0 → 1.5.1`。大改再升中间位，例如 `1.5.x → 1.6.0`。本次只更新前置，梅玲和友纪沿用 1.5.0 最低依赖。

- [x] F6 前置 `fdf47f2` 提供 `tests/Examples/AppearanceProviders.cs`，包含独立角色注册和原版外观替换。缺少单套服装资源时保留可用服装和原偏好。目标背景缺失或回调失败时拒绝切换，恢复原选择并保留档案偏好。
- [x] F6 单测 184/184，覆盖模拟外部管理器、档案 A/B、资源恢复和背景回滚。DevEco 补的 3 项背景测试均先复现再通过。独立 Godot 进程验证两张 `NCard` 的原版和异画预览互不影响。Dahlia `08d9278` 源码编译通过。对比 1.5.0，2,412 条类型、方法和字段签名一致。三份 PCK 导出通过，梅玲 57 条和友纪 13 条资源路径完整。
- [ ] F6、F7 实机确认 Gurio.SkinChanger 与 Dahlia 同载时原版外观路由、档案切换和卡面回收。确认原版装备入口受外部管理，当前背景和独立角色仍可切换。
- [ ] F1、F3 记录第一组可比较的冷启动、首次出牌和退局内存。1.5.0 的主观实测未包含定量采样。

## 1.5.0 验证记录

- [x] F3 共享 `CznRuntime.PrewarmRunScene / GetRunScene / ReleaseRunScenes`，背景预算内只提交队列，出牌加入相同路径已提交的线程，未提交时同步回退。`Run` 缓存 128 项有界且按局清理。凛、千鹤切肤按自身目录清理，禁用特效时不启动相应的深度预热。DevEco 加入 4 项按前缀释放缓存测试。
- [x] 1.5.0 验证基线为 cznlib `67e941d`、梅玲 `e9a981a5`、友纪 `cd01273`。前置单测 176 项通过。独立 Godot 60 FPS 上限下 19 项探针通过。四套舞台每套重复排队两次、提交一次，预热完成后播放同步加载 0 次，释放后该路径缓存未命中。梅玲预热清单 57 条、友纪皮肤 13 条路径在新包内均可用。缺少凛休息点场景的负例按预期失败。
- [ ] F7 梅玲 TestTheSpire 旧记录为 85 通过、3 失败、1 跳过。已修订预热注册、0.115 语音增益和攻击收招的旧断言并离线复查。仍须重跑游戏测试，并在两角色同载时补卡面所有权。早先 OpenGL 探针退出时报告 1 个 `RefCounted`，本次无头复测没有该警告，仍需跟踪。
- [ ] F3 仍需两角色游戏内冷启动、首次出牌和退局内存采样。自动 PCK 探针不代替游戏中的混音、卡牌结算和显存核对。

- [x] F5 梅玲、友纪四套默认 UG/UX 调用 `CznCinematicSession`。开场语音与特效在舞台启动后播放，命中按扣除开场的 `elapsed` 判断。卡牌保留伤害逻辑，友纪优先走自定义皮肤委托。凛、千鹤专用演出暂不改动。
- [x] 同房间抢占时先归还模型。同父目标按借出逆序恢复。强制删除舞台时先脱离，等父节点可写再恢复。等待由场景树持有，非暂停时舞台时钟连续两秒无进展会终止演出。命中前中断时仅原战斗仍有效才走普通结算，命中后不重试。
- [x] F4 千鹤的动作锁、攻击目标、预期段数和单体、群攻、技能、防御序列按战斗节点隔离。用前置 1.4.0 的 `CznPresentationLock`、`CznAttackSession` 与 `CznCombatQueue`。旧无节点入口保留给本机调用。
- [ ] F4、F7 实机先测友纪 UX 命中帧敌人可见性、两角色开场混音、关闭演出或切房、同帧连打与多目标层级。再用两名千鹤交错攻击不同目标，检查单方接技能或开大、另一人防御和收尾、死亡复活与切房。复查凛与千鹤的自定义委托。

## 1.3.0 历史记录

- [x] F2 两角色使用 `CznOneShotVfxPool`，移除各自的池。梅玲预热挂在房间，播放挂在招式节点，原生回调结束后延迟移回房间。旧代次、重叠、销毁和退局已用 Godot 探针核对。
- [x] F4 `CznAttackSession` 统一检查新旧请求和收招权。梅玲只等同玩家攻击。友纪统一动画完成、计时与普通攻击归位，离房取消事件和胜利回调，连续 U2 保留待归位信息。凛按模型管理移动，千鹤在现有全局动画锁下保留三类牌续接。修复 0.3 秒按 0.1 秒等待会调用四次的浮点余量问题。
- [ ] 先做友纪近战接连续 U2、换目标、胜利前切房，梅玲连击中断与多层烟雾重叠，凛父节点移动，千鹤跨玩家交错的实机回归。千鹤仍需验证多玩家同时使用该皮肤的情况。
- [x] 原生 Spine 保留原有信号，不自动合批，默认开关未变。

## 1.2.0 历史记录

- [x] A4 的[性能矩阵](../tools/cznlib/BENCHMARK_MATRIX.md)覆盖四套角色或皮肤、UG/UX、预热与合批开关，每组 3 次独立冷启动，共 96 格。已验证合成样本和冲突处理，实测数据尚未录入。
- [x] D1 由 132 增至 136 项单测。新增 `TimeoutAndLateSignalAreIsolatedForActorsSharingRequestNumbers`、`TimedOutProtectedLeaseCannotExtendOrReleaseTheNextAction`、`ClearingPoolsDoesNotReuseGenerationsOrInvalidateOtherObjects`、`SamplingResetDiscardsPreviousFrameAndReopensFirstCinematic`。
- [x] D2 探针覆盖首帧中断、父节点退出、租用代次、预热取消和两类缓存。D3 开发指南位于 `cznlib/docs/zh-cn/guide/character-runtime.md`。
- [x] 两角色使用 `CznCinematicFirstDraw` 和 `CznScenePrewarmer`。友纪原生特效由 `AcquireNativeVfx` 分池复用，角色保留原生信号和粒子清理。

## 已完成

- [x] 梅玲和友纪只构建 STS2 0.115，当前强制依赖 cznlib 1.6.0 与 RitsuLib 0.6.26。角色项目直接引用同级前置源码。前置的 DLL、Spine DLL 与 PCK 独立部署。
- [x] 梅玲保留 170 距离、原倍速与瞬间模式，接入冲刺、同玩家攻击续接、动作抢占与死亡清理。角色保留伤害结算与时间轴。
- [x] 友纪接入瞬移锚点、命中等待及超时隔离。当前 `chaos_yuki.skel` 事件数为 0，U3 准备结束时补放起跳特效。凛用局部坐标归位。千鹤按施法者判断攻击、技能与能力续接，有等待上限。
- [x] 友纪、凛、千鹤和外部皮肤统一按档案恢复。资源缺失时保留偏好，激活异常时回滚。保留外部注册回调和 Dahlia 调用的特效池旧签名。支持 NCard 单实例预览。
- [x] 两角色共享有界场景缓存，卡面池和公共特效池检查租用代次。预热、合批、指标采集独立控制。保留角色专用 Spine 播放和清理逻辑。
- [x] 两角色 TestTheSpire 构建脚本、测试清单与测试工程切到 0.115。测试工程禁止重复构建间接项目引用。导出过程保留已有 `.gdignore`。

## 实机验收

- [ ] 普通、快速、瞬间各跑同目标连打、换目标、攻击接技能、多段中断、回合结束、死亡复活与切房。记录落点、透明度、层级、命中次数和最终归位。联机追加两位玩家交错出牌。
- [ ] 梅玲复查悬停取消、UG/UX 抢占冲刺与命中追击。友纪复查 U2 两段、U3 起跳仅一次、超时后接下一张牌。凛复查父节点移动时归位。千鹤复查攻击接技能或能力，并检查最终只收尾一次。
- [ ] 分别在档案 A/B 选凛和千鹤，切档、重启、撤下再恢复外部皮肤。核对缺资源时可用、恢复后回到原选择，检查模型、音效、选角背景、商店和营火。混装 Dahlia 与外部换肤管理器复查卡面预览、切换和旧 DLL 调用。
- [ ] 同包、同战斗、同画质分别跑预热与合批的四种组合。每组冷启动至少三次，UG、UX 分开作为首次演出。保留采样帧数、首发最大帧耗时、连击 P99、同一时点的绘制调用与显存。无对照结果前保留默认开关。

## DevEco 可独立领取的任务

每项单独提交，限工具、测试和记录。输入从命令行提供，输出放在 `tmp/`。不覆盖游戏目录，不改战斗结算或资源。

1. [x] 在 `YukiMod/tools` 增加可重复运行的 Godot 无头包检查。读取 `LinSkin.cs`、`ChizuruSkin.cs` 对应的必需资源清单，挂载给定 PCK，使用 `ResourceLoader.Exists` 核对当前 13 个去重路径。缺一项要打印完整路径并以非零码退出。补齐一例故意缺失的测试。
2. [x] 在 `cznlib/tests/cznlib.Tests` 增加五语诊断词条一致性测试。核对 `eng/jpn/kor/zhs/zht` 的 `warmup`、`spine_batch`、`benchmark` 标题与描述，检查空值与重复键。输出缺失语言和键名。
3. [x] 在 `YukiMod/tools` 做只读 Spine 事件清单工具。输入骨骼文件，输出版本、动画名、时长、事件名和时间。当前 `chaos_yuki.skel` 应报告 4.2.29、零事件。核对 `jump` 等配置引用并列出未匹配项，禁止自动改骨骼。
4. [x] 在 `MeiLinMod-sts2/tools/cznlib` 增加 `cznlib.benchmark` 日志转 CSV 工具。附两份小样本和预期 CSV。按会话、角色、UG/UX、开关组合保留原始值，标记零帧或缺字段的无效样本，禁止把缺测记成收益。

## 本地复查

在梅玲仓库运行。两份角色测试工程先分别执行各自的 `tools/build_testthespire_115.ps1`。以下命令只构建和运行独立探针。直接导出 PCK 时前置使用 `Windows Desktop`，两个角色使用 `BasicExport`。

```powershell
dotnet build MeiLinMod.csproj -p:IsInnerGodotExport=true -p:RitsuLibAutoCopy=false "-p:ModsPath=$PWD/tmp/motion/shared/" "-p:LegacyModsPath=$PWD/tmp/motion/shared/"
dotnet build ../YukiMod/YukiMod.csproj -p:IsInnerGodotExport=true -p:RitsuLibAutoCopy=false "-p:Sts2Path115=D:\steam\steamapps\common\Slay the Spire 2" "-p:ModsPath=$PWD/tmp/motion/shared/" "-p:LegacyModsPath=$PWD/tmp/motion/shared/"
dotnet test ../cznlib/tests/cznlib.Tests/cznlib.Tests.csproj -p:RunPckExport=false -p:CopyModOnBuild=false -p:RitsuLibAutoCopy=false
dotnet build ../cznlib/cznlib.csproj -p:VerifyCombatMotion=true -p:RunPckExport=false -p:CopyModOnBuild=false -p:RitsuLibAutoCopy=false
godot --headless --path ../cznlib --fixed-fps 60 --quit-after 240 res://tools/godot/VerifyCombatMotion.tscn
```

探针使用 Godot 4.5.1 Mono，输出应含 `CombatMotion PASS`。验证后重新构建不含探针的 cznlib 用于打包。诊断环境变量为 `CZNLIB_WARMUP`、`CZNLIB_SPINE_BATCH`、`CZNLIB_BENCHMARK`，默认依次为开、开、关。

## 2027-01-01 验证记录 · 千鹤多人动作隔离

友纪 `a1196da`，沿用 cznlib `0d9aa34` 和梅玲 `26ac6bfa` 的运行文件。旧友纪 `6c4df05` 在独立模拟中让 A、B 各向不同敌人发起一次攻击，结果只留下一个 A 的序列，目标被 B 覆盖且总段数变为 2。此前最终收尾已按玩家检查队列，出错点更早，在攻击数据和追加段数时已共用同一状态。

- 新版 `YukiMod/tests/ChizuruIsolation` 链接实际协调器、攻击补丁、四种序列和整合包前置 DLL。三组检查均通过，涵盖两人独立排队与命中、重复结束、单方打断、异步收尾、同步完成、离树和重入。运行方法见友纪 `docs/runtime-hook-notes.zh-CN.md` 第 12 节。DevEco CLI 提供了交错用例初稿，已按节点生命周期修正。战斗节点和渲染回调由测试替身提供。
- 友纪 TestTheSpire 工程编译通过，保留原有 17 条警告。重新导出友纪 PCK，13 个皮肤路径通过，缺失路径负例通过。Godot OpenGL 分别从两版 PCK 加载千鹤的 1060 资源，用两个 SpineSprite 同屏交错播放五组动作。两版对应截图的 SHA-256 全部相同，一方退出后另一方能继续播放。护甲与手臂悬空的姿态在旧版也有，未改美术。GPU 初始化日志含 `NVAPI_EXECUTABLE_ALREADY_IN_USE`，未影响渲染与取帧。
- 本机产物 `tmp/czn-phase5/cznlib-140-chizuru.zip` 已逐项比对 11 个文件，另需 STS2-RitsuLib 0.6.26。`baseline.log`、`actor.log`、`compare4/`、`compare5/`、`package.log` 记录对照结果。未写入游戏目录，未运行游戏内 TestTheSpire 或联机。千鹤 UX 仍独占相机，同屏第二次 UX 回退普通结算，须在实机核对。性能矩阵仍待采集。

## 2027-01-01 验证记录 · 1.4.0

配套提交为 cznlib `0d9aa34`、友纪 `6c4df05`。库测试 172 项通过，其中时间轴新增 25 项。两角色 TestTheSpire 工程均编译通过，友纪保留 17 条既有警告。皮肤包 13 个路径通过，故意缺失一项时按预期返回非零码。

Godot 4.5.1 Mono 挂载两个角色包，`--max-fps 60` 无头一次、OpenGL 两次，每轮 14 个通过标记，未出现退出警告。四个舞台完整播放，8 条声音资源可读。探针覆盖开场、单次命中、同父目标归还、抢占、强制销毁、战斗结束、声音与卡牌异常。两轮渲染从开场到命中的舞台计时如下，单位为秒。

| 演出 | 开场时长 | 命中配置（扣除开场） | 第一轮（含开场） | 第二轮（含开场） |
| --- | ---: | ---: | ---: | ---: |
| 梅玲 UG | 0 | 2.200 | 2.201 | 2.206 |
| 梅玲 UX | 1.600 | 2.700 | 4.316 | 4.308 |
| 友纪 UG | 0 | 3.700 | 3.710 | 3.711 |
| 友纪 UX | 1.334 | 4.066 | 5.406 | 5.402 |

探针使用无贴图的目标节点，友纪 UX 命中截图只见暗背景，需在游戏中核对敌人显示。未启动游戏或运行游戏内 TestTheSpire，未验证听感、实战伤害、联机或性能收益。加速无头 `--fixed-fps 60` 退出偶见 `RefCounted` 警告。独立脚本仅异步加载 36 次贴图也能复现，同步对照与限速四组均未复现。保留异步加载，实机退局时继续观察。

本机 `tmp/czn-phase4/` 保留 `paced.log`、`gpu-1.log`、`gpu-2.log`、`loader-*.log`、截图及 `package.log`。`cznlib-140.zip` 内 11 个文件逐项比对 SHA-256，常规 DLL 不含探针，包外另需 STS2-RitsuLib 0.6.26。未覆盖游戏目录。

## 2027-01-01 验证记录 · 1.3.0

配套提交为 cznlib `63cdfe7`、友纪 `ef4f0c1`。库测试 147 项通过，含 DevEco CLI 新增的 10 项与两个回调同时尝试收招的补充用例。两角色 TestTheSpire 工程均编译通过，友纪保留 17 条既有警告。使用模拟的延迟队列独立验证友纪胜利回调在房间退出前后正确失效。皮肤包 13 个路径通过，缺失路径负例及性能矩阵工具自测通过。

Godot 4.5.1 Mono 挂载两角色新包，无头一次及 OpenGL 三轮各 8 个通过标记。检查两角色 UG/UX 开场和中断、友纪原生特效、梅玲双层烟雾在不同招式节点连续播放、池和移动探针。未启动游戏或运行游戏内 TestTheSpire，未测联机、完整演出和性能收益。

本机 `tmp/czn-phase3/` 保留 `probe.log`、`gpu-13.log` 至 `gpu-15.log`、五张截图及 `package.log`。`cznlib-130.zip` 内 11 个文件已逐项比对 SHA-256，常规 DLL 不含探针，包外另需 RitsuLib 0.6.26。未覆盖游戏目录。

## 2027-01-01 验证记录 · 1.2.0

配套提交为 cznlib `b102087`、友纪 `8dfc619`，DevEco 性能矩阵初版为 `df56ab6b`。本轮补核了三个间接采样入口和元数据冲突。136 项库测试通过，两角色 TestTheSpire 工程编译成功，友纪保留 17 条原有警告。六个 Python 工具自测通过，友纪新 PCK 的 13 个皮肤路径可解析，故意缺失路径的测试按预期非零退出。

Godot 4.5.1 Mono 挂载两角色新包，验证四个 UG/UX 舞台的首帧、启动和中断恢复。以 `step_player_move_f.tscn` 的 `eff_f` 验证原生 Spine 重借、播放两次和解绑。无头探针通过，最后三轮 OpenGL 渲染各有六个通过标记，未再报告泄漏。较早一次运行中的单个 `RefCounted` 退出警告尚未确认来源。仅使用替身节点，没有覆盖游戏内命中结算、联机、完整演出和帧耗时。

在 `tmp/czn-phase2` 可查看 `probe.log`、`gpu-13.log` 至 `gpu-15.log`、截图、`matrix/plan.csv` 和 `package.log`。`cznlib-120.zip` 的 11 个文件逐个核对 SHA-256，正式 DLL 不含探针。包内不含 RitsuLib。没有覆盖游戏目录。

## 2027-01-01 早期验证记录

cznlib 单测 125 项通过，Godot 无头探针通过。三个正式项目和两个角色测试工程编译成功。三个 PCK 已分别导出并在同一 Godot 进程中挂载，凛与千鹤的 13 个必需路径均可解析。尚未启动游戏或执行游戏内 TestTheSpire 套件，实机验收项保持未勾选。

## 2027-01-01 DevEco 独立任务验证记录

以下 4 项均只提交工具/测试/样本/文档，临时输出位于各自 `tmp/`，未覆盖游戏目录，未改战斗结算或资源，未推送远端。

- 皮肤 PCK 检查（YukiMod `26861fb`）：`python tools/test_check_skin_pck.py --positive-pck tmp/pck_check/YukiMod_positive.pck`。从 `LinSkin.cs`（7 项）与 `ChizuruSkin.cs`（6 项）提取并去重得到 13 个必需路径；正向 `RESULT PASS checked=13 missing=0`（退出码 0）；故意缺失负向 `RESULT FAIL checked=13 missing=1` 并打印 `MISSING res://YukiMod/skins/lin/scenes/characters/lin_rest_site.tscn`（退出码 1）。
- 五语词条一致性（cznlib `f7554d8`）：`dotnet test E:\DATA\GODOT\MyMod\cznlib\tests\cznlib.Tests\cznlib.Tests.csproj -p:RunPckExport=false -p:CopyModOnBuild=false -p:RitsuLibAutoCopy=false`，132 项全部通过（新增 7 项，覆盖真实五语通过、缺失语言、缺失键、空/空白值、原始 JSON 重复键）。使用 `Utf8JsonReader` 扫描并定位到具体语言与键名。
- Spine 事件清单（YukiMod `1122bdc`）：`python tools/test_spine_event_inventory.py`。`chaos_yuki.skel` 报告 `SPINE_VERSION 4.2.29`、61 个动画、事件定义 0、动画事件 0；扫描 `ChaosTeleportAttackProfiles.cs` 得到引用 `jump`，`UNMATCHED jump`；骨骼 SHA-256 与 mtime 前后一致。
- 性能日志转 CSV（MeiLinMod-sts2 `2c91f2b9`）：`python tools/cznlib/test_log_to_csv.py`。按实际 `cznlib.benchmark:benchmark_enabled=... combo_frames=...` 快照格式解析，保留原始值；`sample_valid` 4 行全部有效，`sample_invalid` 6 行全部无效并标记零帧/缺字段/关闭/缺上下文原因，缺失指标留空而非填 0；两份输出与预期 CSV 严格一致。
