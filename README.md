# MeiLinMod

《Slay the Spire 2》梅铃角色 Mod。

## 当前基线

- STS2 0.115
- Godot 4.5.1 Mono
- .NET 9
- STS2.RitsuLib 0.6.26
- cznlib 1.6.6

MeiLinMod 不依赖 BaseLib。攻击位移、连续攻击衔接、命中等待、四段烟尘和脚步音、治疗、格挡、受击、双方破盾、新增原版状态、卡牌外观和梅玲皮肤选择使用 cznlib 的共享 API。卡牌结算、出手时机、语音和角色专属时间轴仍由 MeiLinMod 控制。

角色语音和前置特效跟随游戏的总音量和音效滑块。角色音量仍可单独调整。每次播放时读取设置。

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

同载回归需要先在测试目录安装友纪 v0.3.2 及以上版本，再给 `RunSts2Tests` 加上 `-p:MeiLinTestWithYuki=true`。测试清单会显式依赖友纪，确保两角色先于测试入口加载。默认单角色模式会跳过同载用例。

本轮梅玲与友纪 v0.3.4 同载 `90/90`、友纪 `54/54`、cznlib 单元测试 `212/212` 通过。实机待查项目见[接入清单](docs/CZNLIB_FULL_INTEGRATION.md)。

`build_testthespire_113.ps1` 和 `skills/sts2-migrate-to-113` 只服务于历史版本迁移复查。
