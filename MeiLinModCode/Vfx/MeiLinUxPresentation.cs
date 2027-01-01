using cznlib.Presentation;
using cznlib.Runtime;
using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using Godot;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.Nodes.Rooms;
using MeiLinMod.MeiLinModCode.Character;
using MeiLinMod.MeiLinModCode.Mechanics.Settings;
using MeiLinMod.MeiLinModCode.Services;
using MeiLinCharacterModel = MeiLinMod.MeiLinModCode.Character.MeiLinMod;

namespace MeiLinMod.MeiLinModCode.Vfx;

/// <summary>One card play owns one cinematic; the card retains all damage rules.</summary>
public static class MeiLinUxPresentation
{
    private const string SceneDir = "res://MeiLinMod/scenes/vfx/ux/";
    private const string OpeningNode = "MeiLinUxOpening";
    public const string ScenePath = SceneDir + "presentation.tscn";

    private static bool CanPresent(NCombatRoom room) =>
        GodotObject.IsInstanceValid(room) && !room.IsQueuedForDeletion() && NCombatRoom.Instance == room &&
        !CombatManager.Instance.IsOverOrEnding && MeiLinMod.MeiLinModCode.Config.MeiLinModConfig.UseCombatEffects &&
        MeiLinSharedSettings.UltimateCinematicsEnabled;

    internal static Node? PrefetchOpening(NCombatRoom room) =>
        CznCinematicFirstDraw.PrefetchOpening(room, OpeningNode, SceneDir,
            () => CanPresent(room));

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
                  CanPresent(room),
            onStarted: () =>
            {
                MeiLinAudioService.TryPlayUxVoice(caster.Player);
                MeiLinAudioService.TryPlayUxSound(caster.Player);
            },
            onHit: played =>
            {
                if (played) MeiLinAudioService.SuppressNextDefaultCastSfx(caster.Player);
                return onHit(played);
            },
            warn: message => MainFile.Logger.Warn($"[{ScenePath}] {message}"),
            opening: () => PrefetchOpening(room));
    }
}
