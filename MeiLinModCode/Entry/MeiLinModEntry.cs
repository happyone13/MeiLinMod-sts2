using cznlib.Warmup;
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
    private static bool _characterEffectsPreloaded;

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
        if (_characterEffectsPreloaded)
            return;
        _characterEffectsPreloaded = true;

        if (MeiLinMod.MeiLinModCode.Config.MeiLinModConfig.UseChaosCardDynamicPortraits)
        {
            CznScenePrewarmer.EnqueueRange(
                CardSpinePortraitPatch.GetDynamicPortraitScenePaths(),
                CardSpinePortraitPatch.SeedScene);
        }

        if (!MeiLinMod.MeiLinModCode.Config.MeiLinModConfig.UseCombatEffects)
            return;

        if (MeiLinSharedSettings.UltimateCinematicsEnabled)
        {
            CznScenePrewarmer.Enqueue(MeiLinUgPresentation.ScenePath, MeiLinUgPresentation.SeedScene);
            CznScenePrewarmer.Enqueue(MeiLinUxPresentation.ScenePath, MeiLinUxPresentation.SeedScene);
        }

        CznScenePrewarmer.EnqueueRange(
            MeiLinCommandVfxCoordinator.GetAllConfiguredScenePaths(),
            MeiLinVfxHelper.SeedScene);
        CznScenePrewarmer.EnqueueRange(
            MeiLinAttackMovementController.GetPreloadScenePaths(),
            MeiLinVfxHelper.SeedScene);
        CznScenePrewarmer.EnqueueRange(
            MeiLinStanceVfxController.GetPreloadScenePaths(),
            MeiLinVfxHelper.SeedScene);

        Logger.Info("[MeiLinVfx] Scheduled budgeted background VFX & dynamic portrait prewarm.");
    }
}
