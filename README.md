# MeiLinMod

《Slay the Spire 2》梅铃角色 Mod。

## 当前基线

- STS2 0.115
- Godot 4.5.1 Mono
- .NET 9
- STS2.RitsuLib 0.6.26
- cznlib 1.6.1

MeiLinMod 不依赖 BaseLib。攻击位移、连续攻击衔接、命中等待、卡牌外观和梅玲皮肤选择使用 cznlib 的共享 API。卡牌结算、VFX 时序、音频和角色专属时间轴仍由 MeiLinMod 控制。

## 构建和导出

主项目是 `MeiLinMod.csproj`。构建会复制 DLL 和 manifest，Godot 可用时导出 `BasicExport` PCK。验证时使用 `IsInnerGodotExport=true` 并把产物输出到工作区临时目录，不写入正式游戏 Mods 目录。

## 测试

测试项目是 `tests/MeiLinMod.Tests`，测试 Mod ID 和名称都是 `MeiLinMod.Tests`。`TestTheSpire` 是测试运行框架。

```powershell
powershell -File tools/build_testthespire_115.ps1
dotnet msbuild tests\MeiLinMod.Tests\MeiLinMod.Tests.csproj -restore -t:RunSts2Tests `
  -p:Sts2Path="D:\Steam\steamapps\common\Slay the Spire 2" `
  -p:IsInnerGodotExport=true
```

当前回归结果为梅玲 `87` 项中 `86` 项通过、`1` 项跳过，友纪 `53/53` 通过，cznlib 单元测试 `200/200` 通过。编译成功不能替代 TestTheSpire、PCK 内容检查或游戏内验证。

`build_testthespire_113.ps1` 和 `skills/sts2-migrate-to-113` 只服务于历史版本迁移复查。
