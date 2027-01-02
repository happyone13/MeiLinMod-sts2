using cznlib.Presentation;
using MeiLinMod.MeiLinModCode.Character;
using MeiLinMod.MeiLinModCode.Mechanics.CardHoldOverlay;
using MeiLinMod.MeiLinModCode.Services;
using MeiLinMod.MeiLinModCode.Vfx;
using MegaCrit.Sts2.Core.Commands;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.Saves;
using MegaCrit.Sts2.Core.Settings;
using STS2RitsuLib.Patching.Models;

namespace MeiLinMod.MeiLinModCode.Patches;

public sealed class MeiLinTriggerAnimPatch : IPatchMethod
{
    public static string PatchId => "MeiLinMod.Animation.TriggerAnim";

    public static bool IsCritical => false;

    public static string Description => "Route MeiLin attack TriggerAnim through custom animation and VFX flow";

    public static ModPatchTarget[] GetTargets() =>
    [
        PatchTarget.Method(typeof(CreatureCmd), nameof(CreatureCmd.TriggerAnim), typeof(Creature), typeof(string), typeof(float))
    ];

    public static bool Prefix(Creature creature, string triggerName, float waitTime, ref Task __result)
    {
        if (!string.Equals(triggerName, "Attack", StringComparison.Ordinal) ||
            !creature.IsPlayer)
        {
            return true;
        }

        bool isMeiLin = MeiLinTarget.IsTarget(creature.Player);
        MainFile.Logger.Info(
            $"[MeiLinTriggerAnimPatch] Player attack trigger. character={creature.Player?.Character?.Id.Entry ?? "<null>"}, isMeiLin={isMeiLin}");

        if (!isMeiLin)
            return true;

        if (SaveManager.Instance.PrefsSave.FastMode == FastModeType.Instant)
        {
            __result = Task.CompletedTask;
            return false;
        }

        var command = CznAttackContext.CurrentCardAttackFor(creature);
        var segment = MeiLinBattleAnimationService.ConsumeNextAttackSegment(creature, command?.SingleTarget);
        MainFile.Logger.Info(
            $"[MeiLinTriggerAnimPatch] Attack trigger intercepted. command={segment.Command}, remaining={segment.RemainingSegments}, hasTarget={segment.Target != null}");

        __result = PlayAttackSegmentAsync(creature, segment, waitTime);
        return false;
    }

    private static async Task PlayAttackSegmentAsync(
        Creature caster,
        MeiLinBattleAnimationService.AttackSegment segment,
        float waitTime)
    {
        using var actionScope = MeiLinPresentation.BeginAction(caster);
        if (actionScope == null)
            return;
        var completed = false;
        var superseded = false;
        try
        {
            await MeiLinAttackMovementController.MoveToTargetIfNeededAsync(caster, segment.Target);
            if (!actionScope.IsCurrent || caster.IsDead)
                return;
            superseded = !await MeiLinAttackMovementController.WaitForSwingAsync(caster, () => actionScope.IsCurrent);
            if (superseded || !actionScope.IsCurrent || caster.IsDead)
                return;
            actionScope.ProtectFor(TimeSpan.FromSeconds(
                MeiLinCommandVfxCoordinator.GetSegmentProtectionSeconds(segment.Command)));

            if (segment.IsFirstSegment)
                MeiLinAudioService.TryPlayAttackVoice(caster.Player);

            await MeiLinCommandVfxCoordinator.PlayCommandSegmentAsync(
                segment.Command,
                caster,
                segment.Target,
                waitTime,
                queueEndAnimation: segment.RemainingSegments == 0);

            completed = true;
        }
        catch (Exception ex)
        {
            MainFile.Logger.Info($"[MeiLinTriggerAnimPatch] Attack segment failed. command={segment.Command}, ex={ex.GetType().Name}: {ex.Message}");
        }
        finally
        {
            if (!superseded && actionScope.IsCurrent && caster.IsAlive)
                FinishMovement();
        }

        void FinishMovement()
        {
            if (completed)
            {
                MeiLinAttackMovementController.ScheduleReturnAfterSegment(
                    caster,
                    segment.Command,
                    isFinalSegment: segment.RemainingSegments == 0,
                    hasFollowingPlay: segment.HasFollowingPlay);
            }
            else
            {
                MeiLinAttackMovementController.ForceReturnSoon(caster, interruptedCommandName: segment.Command);
            }
        }
    }
}
