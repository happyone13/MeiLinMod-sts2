# 攻击牌动画实机验收表

当前分支的 67 个攻击模型按源码入口归类。此表用于记录后续实机结果，调用链只证明已接线。伤害和重放仍由角色负责。

在 0.115.0 隔离测试中，`ReplayAnimationTests` 给梅玲 25 张、友纪 41 张直接攻击各创建一条统一的单段命令，按牌面区分单体和群体，在 `CreatureCmd.TriggerAnim` 核对命令实例。友纪额外核对默认、U2、U3 配置。燕回反单独实际复放打击，核对子牌的两次触发。该检查没有逐牌执行所有原生 `OnPlay`、数值、条件段数和画面，下表继续留给实机记录。

每一行在同一敌人连打、换目标、攻击接技能三种场景确认命中次数与最终位置。标记多段的牌再覆盖中途击杀，标记演出的牌分别开关演出。记录游戏速度、皮肤、异常和日志时间。

## 梅玲

`MeiLinAttackMovementController.OnCardPlaying` 和 `OnAttackStarting` 准备攻击，显式多段再对照 `PrepareAttackAnimation`。

| 卡牌 | 模型 | 入口 | 额外检查 | 实测 |
|---|---|---|---|---|
| 爆燃 | `BaoRan` | 冲刺 | — | 待测 |
| 寸劲：山崩 | `CiQuan` | 冲刺 | — | 待测 |
| 寸劲：碎星 | `CunJin` | 冲刺 | — | 待测 |
| 搓骨 | `CuoGu` | 冲刺 | — | 待测 |
| 二重天 | `ErChongTian` | 冲刺 | — | 待测 |
| 发劲 | `FaJin` | 冲刺 | — | 待测 |
| 火龙惊天 | `HuoLongJingTian` | 冲刺 | 演出时跳过普攻 | 待测 |
| 必可活用于下次 | `HuoYongYuXiaCi` | 冲刺 | — | 待测 |
| 寸劲：开天 | `KaiTian` | 冲刺 | — | 待测 |
| 寸劲：破空 | `LianXie` | 冲刺 | — | 待测 |
| 连云 | `LianYun` | 冲刺 | 显式段数 | 待测 |
| 气破八方 | `QiPoBaFang` | 冲刺 | 群体落点 | 待测 |
| 气震山河 | `QiZhenShanHe` | 冲刺 | 群体落点 | 待测 |
| 寸劲：乱雷 | `RuTao` | 冲刺 | — | 待测 |
| 闪电五连鞭 | `ShanDianWuLianBian` | 冲刺 | 显式段数 | 待测 |
| 寸劲：岩破 | `ShanHe` | 冲刺 | — | 待测 |
| 升龙脚 | `ShengLongJiao` | 冲刺 | 显式段数 | 待测 |
| 收劲 | `ShouJin` | 冲刺 | 群体落点 | 待测 |
| 双龙出海 | `ShuangLongChuHai` | 冲刺 | 显式段数 | 待测 |
| 打击 | `StrikeMeilin` | 冲刺 | — | 待测 |
| 炎爆 | `YanBao` | 冲刺 | — | 待测 |
| 龙之怒 | `YanLongJiangLin` | 冲刺 | 显式段数 | 待测 |
| 引蛇出洞 | `YinSheChuDong` | 冲刺 | — | 待测 |
| 一气呵成 | `YiQiHeCheng` | 冲刺 | 显式段数 | 待测 |
| 灼脉掌 | `ZhuoMaiZhang` | 冲刺 | — | 待测 |

## 友纪

`ChaosTeleportAttackProfiles.Resolve` 优先用指定招式，再匹配友纪攻击牌前缀。凛和千鹤的自定义委托单独验收。

| 卡牌 | 模型 | 入口 | 额外检查 | 实测 |
|---|---|---|---|---|
| 拔刀 | `BaDao` | U2 | 显式段数 | 待测 |
| 彼岸花 | `BiAnHua` | 默认瞬移 | — | 待测 |
| 冰封 | `BingFeng` | 默认瞬移 | — | 待测 |
| 冰雪 | `BingXue` | 默认瞬移 | 显式段数 | 待测 |
| 刀鞘打击 | `DaoQiaoDaJi` | 默认瞬移 | — | 待测 |
| 刀上舞 | `DaoShangWu` | 默认瞬移 | 显式段数 | 待测 |
| 二式 | `ErShiToken` | 默认瞬移 | — | 待测 |
| 高速斩击 | `GaoSuZhanJi` | 默认瞬移 | 群体落点 | 待测 |
| 黑云奥义：黑雾 | `HeiYunAoYiHeiWu` | 默认瞬移 | 显式段数 | 待测 |
| 黑云奥义：灭 | `HeiYunAoYiMie` | 默认瞬移 | 显式段数 | 待测 |
| 黑云奥义：殇 | `HeiYunAoYiShang` | 默认瞬移 | — | 待测 |
| 黑云奥义：临 | `HeiYunMiFaJiangLin` | 默认瞬移 | 显式段数 | 待测 |
| 黑云奥义：影 | `HeiYunMiFaYingFu` | 默认瞬移 | 显式段数 | 待测 |
| 花 | `Hua` | 默认瞬移 | 显式段数 | 待测 |
| 幻变斩 | `HuanBianZhan` | 默认瞬移 | 显式段数 | 待测 |
| 剑舞 | `JianWu` | 默认瞬移 | 显式段数 | 待测 |
| 居合 | `JuHe` | 默认瞬移 | 演出时跳过普攻、群体落点 | 待测 |
| 看破 | `KanPo` | 默认瞬移 | — | 待测 |
| 快速斩 | `KuaiSuZhan` | 默认瞬移 | 显式段数 | 待测 |
| 零式 | `LingShi` | 默认瞬移 | — | 待测 |
| 轮回斩 | `LunHuiZhan` | 默认瞬移 | 显式段数、群体落点 | 待测 |
| 迷惑一击 | `MiHuoYiJi` | U3 | — | 待测 |
| 命定 | `MingDing` | 默认瞬移 | 显式段数、群体落点 | 待测 |
| 纳刀 | `NaDao` | 默认瞬移 | 显式段数 | 待测 |
| 破冰斩 | `PoBingZhan` | 默认瞬移 | 显式段数、群体落点 | 待测 |
| 荣誉 | `RongYu` | 默认瞬移 | — | 待测 |
| 三式 | `SanShiToken` | 默认瞬移 | — | 待测 |
| 影月 | `ShadowMoon` | 默认瞬移 | 演出时跳过普攻 | 待测 |
| 打击 | `StrikeYuki` | 默认瞬移 | — | 待测 |
| 偷袭斩 | `TouXiZhan` | 默认瞬移 | 群体落点 | 待测 |
| 雪 | `Xue` | 默认瞬移 | 显式段数 | 待测 |
| 严寒 | `YanHan` | 默认瞬移 | — | 待测 |
| 燕回反 | `YanHuiFan` | 复放上一张攻击 | 无记录时跳过，复放不重复前移 | 待测 |
| 妖怪狩猎 | `YaoGuaiShouLie` | 默认瞬移 | 显式段数 | 待测 |
| 业火 | `YeHuo` | 默认瞬移 | — | 待测 |
| 一闪 | `YiShan` | 默认瞬移 | 群体落点 | 待测 |
| 明镜止水 | `YiShi` | 默认瞬移 | — | 待测 |
| 一式 | `YiShiToken` | 默认瞬移 | — | 待测 |
| 一现 | `YiXian` | 默认瞬移 | — | 待测 |
| 月 | `Yue` | 默认瞬移 | 显式段数 | 待测 |
| 月影 | `YueYing` | U2 | 演出时跳过普攻 | 待测 |
| 斩破命运 | `ZhanPoMingYun` | 默认瞬移 | 显式段数 | 待测 |
