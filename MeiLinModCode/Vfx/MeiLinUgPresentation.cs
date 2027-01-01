using cznlib.Presentation;
using cznlib.Runtime;
using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using Godot;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.Nodes.Rooms;
using MeiLinMod.MeiLinModCode.Character;
using MeiLinMod.MeiLinModCode.Mechanics.Settings;
using MeiLinMod.MeiLinModCode.Services;
using MeiLinCharacterModel = MeiLinMod.MeiLinModCode.Character.MeiLinMod;

namespace MeiLinMod.MeiLinModCode.Vfx;

/// <summary>One card play owns one cinematic; the card retains all damage rules.</summary>
public static class MeiLinUgPresentation
{
    public const string ScenePath = "res://MeiLinMod/scenes/vfx/ug/presentation.tscn";

    public static void SeedScene(PackedScene? scene) => CznRuntime.SeedScene(ScenePath, scene);

    public static void Preload()
    {
        if (!MeiLinMod.MeiLinModCode.Config.MeiLinModConfig.UseCombatEffects || !MeiLinSharedSettings.UltimateCinematicsEnabled) return;
        CznRuntime.GetRunScene(ScenePath);
    }

    public static async Task PlayAsync(Creature caster, IEnumerable<Creature> targets, Func<bool, Task> onHit)
    {
        if (MeiLinReplayVisuals.ShouldSkip(caster))
        {
            await onHit(false);
            return;
        }

        var room = NCombatRoom.Instance;
        var actor = room != null && GodotObject.IsInstanceValid(room) && room.IsInsideTree() && !room.IsQueuedForDeletion()
            ? room.GetCreatureNode(caster)?.Visuals : null;
        if (!MeiLinMod.MeiLinModCode.Config.MeiLinModConfig.UseCombatEffects
            || !MeiLinSharedSettings.UltimateCinematicsEnabled
            || caster.Player?.Character is not MeiLinCharacterModel
            || room == null || actor == null)
        {
            await onHit(false);
            return;
        }

        using var cinematic = Mechanics.CardHoldOverlay.MeiLinPresentation.BeginCinematic(caster);
        if (cinematic == null)
        {
            await onHit(false);
            return;
        }
        MeiLinBattleAnimationService.ClearPendingContext(caster);
        MeiLinAttackMovementController.ReturnImmediatelyForNonAttack(caster);

        await CznCinematicSession.PlayCombatAsync(room, caster, actor, targets,
            () => CznRuntime.GetRunScene(ScenePath),
            () => cinematic.IsCurrent &&
                  MeiLinMod.MeiLinModCode.Config.MeiLinModConfig.UseCombatEffects && MeiLinSharedSettings.UltimateCinematicsEnabled,
            onStarted: () =>
            {
                MeiLinAudioService.TryPlayUgAttackVoice(caster.Player);
                MeiLinAudioService.TryPlayUgAttackSound(caster.Player);
            },
            onHit: played =>
            {
                if (played) MeiLinAudioService.SuppressNextDefaultAttackSfx(caster.Player);
                return onHit(played);
            },
            warn: message => MainFile.Logger.Warn($"[{ScenePath}] {message}"));
    }
}
