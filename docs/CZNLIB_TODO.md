# 梅玲接入 cznlib

两个仓库均使用 `feat/cznlib-combat-motion`。梅玲基于 `public_beta` 的 `ef901af5` 及分支上的 0.115 提交 `bb9b3d7a`，cznlib 从 `master` 的 `63545af` 开始。Dahlia `08d9278` 作为兼容性参考。

## 第一批交付

- [x] 拉取两个上游基线，建立同名分支，确认 cznlib 能独立构建。
- [x] 增加 0.115 专用构建开关和前置清单。普通构建仍能独立编译，无 cznlib 引用。
- [x] 抽出脚底落点、淡出冲刺、有限连击等待。每个角色独占会话，旧任务不得覆盖新动作的透明度或触发归位。
- [x] 接通梅玲实际攻击路径，保留 170 距离、原倍速、瞬间模式、脚底特效、换目标和瞬间归位。伤害结算仍归角色。
- [x] 验证两个构建的程序集依赖及输出清单，覆盖超时、取消、连续动作和镜像落点。
- [ ] 实机对照同目标连打、换目标、多段中断、非攻击牌、结束回合、死亡和切房。检查位置、透明度、层级、命中次数，普通、快速、瞬间各一轮。

## 第二批交付

- [x] cznlib 增加 `CznPresentationLock` 和 `CznActionLease`。按角色持有，支持优先级抢占、同级显式替换、最短保护期、超时和重置。
- [x] 梅玲接入悬停、普攻、技能时间轴、UG/UX 和死亡清理。命中回调继续使用角色原有时间轴判断，动作被抢占后旧回调不能写回待机。
- [x] cznlib 的 107 个测试通过。Godot 4.5.1 无头探针覆盖大招抢占冲刺、过期释放及透明度恢复。梅玲两种构建均通过。
- [ ] 游戏中复查选牌退出、普攻衔接技能、UG/UX 命中时追击、冲刺中死亡和复活，确认每次伤害只结算一次。

## 复查

从梅玲仓库执行。`UseCznLib` 是构建开关，默认关闭。开启后需要同级 cznlib 源码、对应分支的 1.1.0 前置及 RitsuLib 0.6.26。部署时使用构建输出中的清单，不能用根目录的旧版清单覆盖。前置的 DLL、Spine DLL 和 PCK 需独立部署。

```powershell
dotnet build MeiLinMod.csproj -p:UseCznLib=true -p:IsInnerGodotExport=true -p:RitsuLibAutoCopy=false "-p:ModsPath=$PWD/tmp/motion/shared/" "-p:LegacyModsPath=$PWD/tmp/motion/shared/"
dotnet build MeiLinMod.csproj -p:UseCznLib=false -p:IsInnerGodotExport=true -p:RitsuLibAutoCopy=false "-p:ModsPath=$PWD/tmp/motion/legacy/" "-p:LegacyModsPath=$PWD/tmp/motion/legacy/"
dotnet test ../cznlib/tests/cznlib.Tests/cznlib.Tests.csproj -p:RunPckExport=false -p:CopyModOnBuild=false -p:RitsuLibAutoCopy=false
dotnet build ../cznlib/cznlib.csproj -p:VerifyCombatMotion=true -p:RunPckExport=false -p:CopyModOnBuild=false -p:RitsuLibAutoCopy=false
godot --headless --path ../cznlib --fixed-fps 60 --quit-after 240 res://tools/godot/VerifyCombatMotion.tscn
```

Godot 使用 4.5.1 Mono，确认输出包含 `CombatMotion PASS`。这里验证的是独立节点，仍需游戏内复查。

## 后续顺序

1. 区分队列中的本地攻击、其他玩家和未知动作，验证联机交错出牌。雪接入瞬移、群体落点、Spine 命中事件与超时回退，琳验证局部坐标归位。
2. 补独立角色皮肤读档、切档、缺资源回退和 NCard 实例预览查询。验证雪的外部皮肤与 Dahlia 的旧注册接口。
3. 对象池增加租用代次。预热和 Spine 合批分别开关，对比首发 UG/UX 最大帧耗时、连击 P99、绘制调用和显存后再决定默认值。
