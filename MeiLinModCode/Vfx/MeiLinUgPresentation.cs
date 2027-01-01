using cznlib.Presentation;
using cznlib.Warmup;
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
    private static PackedScene? _scene;

    public static void SeedScene(PackedScene? scene)
    {
        if (scene != null)
            _scene = scene;
    }

    public static void Preload()
    {
        if (!MeiLinMod.MeiLinModCode.Config.MeiLinModConfig.UseCombatEffects || !MeiLinSharedSettings.UltimateCinematicsEnabled) return;
        if (_scene != null) return;
        if (CznScenePrewarmer.TryTakeLoadedImmediate(ScenePath, out var preloaded) && preloaded != null)
        {
            _scene = preloaded;
            return;
        }
        _scene = ResourceLoader.Load<PackedScene>(ScenePath);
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
            () => _scene ??= ResourceLoader.Load<PackedScene>(ScenePath),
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
