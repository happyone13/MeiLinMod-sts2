using cznlib.Runtime;
using cznlib.Cards;
using Godot;
using Godot.Bridge;
using MegaCrit.Sts2.Core.Modding;
using MeiLinMod.MeiLinModCode.Migration;
using MeiLinMod.MeiLinModCode.Mechanics.Settings;
using MeiLinMod.MeiLinModCode.Patches;
using MeiLinMod.MeiLinModCode.StanceVfx;
using MeiLinMod.MeiLinModCode.Telemetry;
using MeiLinMod.MeiLinModCode.Vfx;

namespace MeiLinMod;

[ModInitializer(nameof(Initialize))]
public partial class MainFile : Node
{
    public const string ModId = "MeiLinMod";
    private static bool _portraitsPreloaded;

    public static MegaCrit.Sts2.Core.Logging.Logger Logger { get; } =
        new(ModId, MegaCrit.Sts2.Core.Logging.LogType.Generic);

    public static void Initialize()
    {
        var assembly = typeof(MainFile).Assembly;
        MeiLinRitsuMigration.Initialize();
        MeiLinTelemetryBootstrap.Initialize();
        ScriptManagerBridge.LookupScriptsInAssembly(assembly);
        MeiLinSharedSettings.EnsureSettingsLoaded();
        GloomyEncounterSharedSettings.RegisterProvider(ModId);
    }

    internal static void PreloadCharacterEffects()
    {
        if (!cznlib.Warmup.CznWarmup.Enabled) return;
        if (!_portraitsPreloaded && MeiLinMod.MeiLinModCode.Config.MeiLinModConfig.UseChaosCardDynamicPortraits)
        {
            _portraitsPreloaded = true;
            CznCardSkinRegistry.PrewarmCardPortraits(ModId);
        }

        if (!MeiLinMod.MeiLinModCode.Config.MeiLinModConfig.UseCombatEffects)
            return;

        cznlib.Presentation.CznPresentation.PrewarmDashSteps();
        cznlib.Presentation.CznPresentation.PrewarmDamageFeedback();
        if (MeiLinSharedSettings.UltimateCinematicsEnabled)
        {
            CznRuntime.PrewarmRunScene(MeiLinUgPresentation.ScenePath);
            CznRuntime.PrewarmRunScene(MeiLinUxPresentation.ScenePath);
        }

        foreach (var path in MeiLinCommandVfxCoordinator.GetAllConfiguredScenePaths()
                     .Concat(MeiLinStanceVfxController.GetPreloadScenePaths())
                     .Distinct(StringComparer.Ordinal))
            CznRuntime.PrewarmRunScene(path);
    }
}
