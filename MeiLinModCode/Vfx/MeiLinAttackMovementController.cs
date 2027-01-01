using System.Runtime.CompilerServices;
using Godot;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Commands;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.GameActions;
using MegaCrit.Sts2.Core.Nodes.Combat;
using MegaCrit.Sts2.Core.Nodes.Rooms;
using MegaCrit.Sts2.Core.Runs;
using MegaCrit.Sts2.Core.Saves;
using MegaCrit.Sts2.Core.Settings;
using MeiLinMod.MeiLinModCode.Character;
using MeiLinMod.MeiLinModCode.Config;
using MeiLinMod.MeiLinModCode.Mechanics.CardHoldOverlay;
using STS2RitsuLib;
using cznlib.CombatMotion;
using cznlib.Presentation;
using cznlib.Runtime;

namespace MeiLinMod.MeiLinModCode.Vfx;

public static class MeiLinAttackMovementController
{
    private const float AttackDistance = 170f;
    private const float MinimumMoveDistance = 8f;
    private const float DashDurationSeconds = 0.15f;
    private const float DashFadeSeconds = 0.045f;
    private const float TravelAlphaMultiplier = 0.28f;
    // Give a new hand play time to claim the pose even if the action queue was empty at impact.
    private const float ReturnPadSeconds = 0.18f;
    private const float MultiHitCutSeconds = 0.12f;
    private const float SingleHitCutSeconds = 0.50f;
    private const float AbandonedSegmentReturnPadSeconds = 0.18f;
    private const float MinimumFinalReturnHoldSeconds = 0.38f;
    private const float ChainDeferStepSeconds = 0.06f;
    private const float MaxChainDeferSeconds = 1.40f;
    private const float PositionLockSeconds = 0.75f;
    private const float MovementEffectScale = 1.3f;
    private const string FootEffectMarkerName = "MeiLinFootEff";
    private const string MovementEffectFrontScenePath = "res://MeiLinMod/scenes/vfx/generated/ug_attack/meirin_1027_ug_attack_end_f.tscn";
    private const string MovementEffectBackScenePath = "res://MeiLinMod/scenes/vfx/generated/ug_attack/meirin_1027_ug_attack_end_b.tscn";

    private sealed class MovementSession
    {
        public ICombatState? CombatState;
        public bool HasOrigin;
        public bool Teleported;
        public bool Returning;
        public bool PendingAttackRequested;
        public bool NextChainUsesSecondClip;
        public string? LastSwing;
        public float CutSeconds;
        public Creature? CurrentTarget;
        public Vector2 OriginGlobalPosition;
        public Vector2 AttackGlobalPosition;
        public bool HasOriginalLayer;
        public int OriginalZIndex;
        public bool OriginalZAsRelative;
        public bool HasOriginalAlpha;
        public float OriginalAlpha = 1f;
        public readonly CznCombatMotion Motion = new();
        public Node2D? OriginModel;
        public readonly CznAttackSession Chain = new();
        public int Version => Chain.CurrentId;
    }

    private static readonly ConditionalWeakTable<Creature, MovementSession> Sessions = new();

    private static float GetPaceMultiplier() =>
        SaveManager.Instance.PrefsSave.FastMode switch
        {
            FastModeType.Instant => 0f,
            FastModeType.Fast => 0.65f,
            _ => 1f
        };

    public static bool IsPositionedForChain(Creature? caster)
    {
        return caster != null &&
               Sessions.TryGetValue(caster, out var session) &&
               session.Teleported &&
               !session.Returning;
    }

    public static bool ConsumeNextChainClipUsesSecond(Creature? caster)
    {
        if (caster == null)
            return false;

        var session = Sessions.GetOrCreateValue(caster);
        if (!session.Teleported || session.Returning)
        {
            session.NextChainUsesSecondClip = true;
            return false;
        }

        var useSecond = session.NextChainUsesSecondClip;
        session.NextChainUsesSecondClip = !useSecond;
        return useSecond;
    }

    public static void OnCardPlaying(CardPlayingEvent evt)
    {
        var card = evt.CardPlay?.Card;
        var player = card?.Owner;
        var caster = player?.Creature;
        if (caster == null || !MeiLinTarget.IsTarget(player))
            return;

        if (card!.Type == CardType.Attack &&
            SaveManager.Instance.PrefsSave.FastMode != FastModeType.Instant)
        {
            MeiLinBattleAnimationService.PrepareNextAttackContext(caster, evt.CardPlay!.Target, !evt.CardPlay.IsLastInSeries);
            NotifyAttackCardStarting(caster, evt.CardPlay.Target);
        }
        else
        {
            MeiLinBattleAnimationService.ClearPendingContext(caster);
            ReturnImmediatelyForNonAttack(caster);
        }
    }

    public static void OnAttackStarting(AttackStartingEvent evt)
    {
        var attacker = evt.Attack?.Attacker;
        if (attacker == null || !attacker.IsPlayer || !MeiLinTarget.IsTarget(attacker.Player))
            return;

        if (SaveManager.Instance.PrefsSave.FastMode == FastModeType.Instant)
            return;

        NotifyAttackCardStarting(attacker, null);
    }

    public static void OnCombatEnded(CombatEndedEvent _)
    {
        MeiLinPresentation.Reset();
        // Keep the generation monotonic for delayed callbacks that look up the same creature.
        foreach (var pair in Sessions)
            RestoreAndReset(pair.Value);
        MeiLinBattleAnimationService.ResetCombatState();
    }

    internal static void CancelMovement(Creature caster)
    {
        MeiLinBattleAnimationService.ForgetActor(caster);
        if (Sessions.TryGetValue(caster, out var session))
            RestoreAndReset(session);
    }

    private static void RestoreAndReset(MovementSession session)
    {
        CancelActiveTween(session);
        if (session.Teleported && session.HasOrigin &&
            session.OriginModel is { } model && GodotObject.IsInstanceValid(model) &&
            !model.IsQueuedForDeletion() && model.IsInsideTree())
        {
            model.GlobalPosition = session.OriginGlobalPosition;
            RestoreAlpha(model, session);
            if (session.HasOriginalLayer)
            {
                model.ZAsRelative = session.OriginalZAsRelative;
                model.ZIndex = session.OriginalZIndex;
            }
        }
        ResetSession(session);
    }

    public static void NotifyAttackCardStarting(Creature? caster, Creature? target)
    {
        if (caster == null || !Sessions.TryGetValue(caster, out var session) || !session.Teleported)
            return;

        // A played attack can fizzle without ever triggering an animation. Keep the bounded
        // return waiter alive until MoveToTargetIfNeededAsync actually takes ownership.
        CznBenchmarkRuntime.MarkCombatAction();
        session.PendingAttackRequested = true;
        var pace = MathF.Max(0.2f, GetPaceMultiplier());
        StartPositionLock(caster, session.Version, session.AttackGlobalPosition, PositionLockSeconds * pace);
    }

    public static void ReturnImmediatelyForNonAttack(Creature? caster)
    {
        if (caster == null) return;
        MeiLinBattleAnimationService.AbortActiveAttack(caster);
        if (!Sessions.TryGetValue(caster, out var session) || !session.Teleported)
            return;

        session.PendingAttackRequested = false;
        session.Returning = true;
        session.Chain.Begin();

        var room = NCombatRoom.Instance;
        NCreature? casterNode = null;
        try
        {
            casterNode = room?.GetCreatureNode(caster);
        }
        catch
        {
            casterNode = null;
        }

        if (casterNode == null || !GodotObject.IsInstanceValid(casterNode))
        {
            ResetSession(session);
            return;
        }

        var model = GetModelRoot(casterNode);
        var origin = session.HasOrigin ? session.OriginGlobalPosition : model.GlobalPosition;
        PlayMovementEffect(GetCreatureFootAnchor(casterNode), CznCue.DashTargetMove);
        CancelActiveTween(session);
        RestoreAlpha(model, session);
        RestoreLayer(casterNode, session);
        var previous = session.LastSwing;
        ResetSession(session);

        model.GlobalPosition = origin;
        PlayMovementEffect(GetCreatureFootAnchor(casterNode), CznCue.DashPlayerArrive);
        if (previous != null)
            MeiLinCommandVfxCoordinator.QueueAttackEndToIdle(caster, previous);
    }

    // Kept for external callers using the UG ending layers. Ordinary steps use CznPresentation.
    public static IEnumerable<string> GetPreloadScenePaths()
    {
        yield return MovementEffectFrontScenePath;
        yield return MovementEffectBackScenePath;
    }

    public static MeiLinVfxPrewarmReport PreloadMovementEffects()
    {
        return MeiLinVfxHelper.Prewarm(GetPreloadScenePaths());
    }

    public static async Task MoveToTargetIfNeededAsync(Creature caster, Creature? target)
    {
        if (!MeiLinModConfig.UseCombatEffects ||
            SaveManager.Instance.PrefsSave.FastMode == FastModeType.Instant)
        {
            return;
        }

        if (target == null || !TryGetRoomAndNodes(caster, target, out _, out var casterNode, out var targetNode))
            return;

        var session = Sessions.GetOrCreateValue(caster);
        if (!ReferenceEquals(session.CombatState, caster.CombatState))
        {
            CancelActiveTween(session);
            ResetSession(session);
            session.CombatState = caster.CombatState;
        }

        var model = GetModelRoot(casterNode);
        var pace = GetPaceMultiplier();

        if (!session.HasOrigin)
        {
            session.OriginModel = model;
            session.HasOrigin = true;
            session.OriginGlobalPosition = model.GlobalPosition;
        }

        if (!session.HasOriginalAlpha)
        {
            session.HasOriginalAlpha = true;
            session.OriginalAlpha = model.Modulate.A;
        }

        var targetFoot = GetCreatureFootAnchor(targetNode);
        if (targetFoot == Vector2.Zero)
            return;

        // Already in close-combat position beside the SAME target: stay seamlessly without re-dashing!
        if (session.Teleported && !session.Returning &&
            ReferenceEquals(session.CurrentTarget, target) &&
            target.IsAlive)
        {
            CancelActiveTween(session);
            session.PendingAttackRequested = false;
            session.Chain.Begin();
            model.GlobalPosition = session.AttackGlobalPosition;
            StartPositionLock(caster, session.Version, session.AttackGlobalPosition, PositionLockSeconds * pace);
            return;
        }

        var planned = ComputeDesiredGlobalPositionByFoot(casterNode, targetFoot, AttackDistance, caster.Side);

        if (session.Teleported && !session.Returning &&
            planned.DistanceTo(model.GlobalPosition) < MinimumMoveDistance)
        {
            CancelActiveTween(session);
            session.PendingAttackRequested = false;
            session.CurrentTarget = target;
            session.AttackGlobalPosition = planned;
            session.Chain.Begin();
            StartPositionLock(caster, session.Version, planned, PositionLockSeconds * pace);
            return;
        }

        if (!session.Teleported && planned.DistanceTo(model.GlobalPosition) < MinimumMoveDistance)
            return;

        bool wasAlreadyOut = session.Teleported;
        CancelActiveTween(session);
        session.Teleported = true;
        session.Returning = false;
        session.PendingAttackRequested = false;
        session.CurrentTarget = target;
        session.AttackGlobalPosition = planned;
        if (!wasAlreadyOut)
            session.NextChainUsesSecondClip = true;
        session.Chain.Begin();
        var version = session.Version;

        MainFile.Logger.Info($"[MeiLinMove] Dash to target. origin={session.OriginGlobalPosition}, targetFoot={targetFoot}, planned={planned}, chainedTargetSwitch={wasAlreadyOut}, pace={pace:0.##}");
        if (!wasAlreadyOut)
            TryPlayDashReadyAnimation(casterNode);
        PlayMovementEffect(GetCreatureFootAnchor(casterNode), CznCue.DashPlayerMove);
        RaiseAboveEnemies(casterNode, targetNode, session);

        var arrived = await RunMotionTweenAsync(
            casterNode,
            model,
            session,
            version,
            planned,
            MathF.Max(0.05f, DashDurationSeconds * pace),
            returning: false);

        if (!arrived || session.Version != version || !GodotObject.IsInstanceValid(casterNode))
            return;

        model.GlobalPosition = planned;
        PlayMovementEffect(GetCreatureFootAnchor(casterNode), CznCue.DashTargetArrive);
        StartPositionLock(caster, version, planned, PositionLockSeconds * pace);
    }

    // MoveToTargetIfNeededAsync claimed the new generation before this wait. The previous
    // return cannot interrupt the swing. Read the native track, including pauses and hitstop.
    internal static Task<bool> WaitForSwingAsync(Creature caster, Func<bool> ownsAction)
    {
        if (!Sessions.TryGetValue(caster, out var session) || !session.Teleported ||
            session.LastSwing is not { } previous) return Task.FromResult(true);
        if (NCombatRoom.Instance is not { } room || room.GetCreatureNode(caster) is not { } actor ||
            !GodotObject.IsInstanceValid(actor) || !actor.IsInsideTree()) return Task.FromResult(false);
        var tree = actor.GetTree();
        return session.Chain.WaitForSwingAsync(session.Version, 1.0,
            () => ownsAction() && caster.IsAlive && ReferenceEquals(NCombatRoom.Instance, room) &&
                  ReferenceEquals(caster.CombatState, session.CombatState) && GodotObject.IsInstanceValid(actor) &&
                  actor.IsInsideTree() && !actor.IsQueuedForDeletion(),
            () =>
            {
                using var track = actor.SpineAnimation.GetCurrentTrack();
                return track == null || track.GetAnimationName() != previous || track.IsComplete() ||
                       track.GetTrackTime() >= session.CutSeconds;
            },
            async () =>
            {
                double delta = tree.Paused ? 0 : actor.GetProcessDeltaTime();
                await tree.ToSignal(tree, SceneTree.SignalName.ProcessFrame);
                return delta;
            });
    }

    public static void ScheduleReturnAfterSegment(Creature caster, string commandName, bool isFinalSegment) =>
        ScheduleReturnAfterSegment(caster, commandName, isFinalSegment, hasFollowingPlay: false);

    internal static void ScheduleReturnAfterSegment(Creature caster, string commandName, bool isFinalSegment,
        bool hasFollowingPlay)
    {
        var session = Sessions.GetOrCreateValue(caster);
        if (!session.Teleported)
            return;

        var pace = MathF.Max(0.2f, GetPaceMultiplier());
        session.LastSwing = commandName;
        session.CutSeconds = isFinalSegment ? SingleHitCutSeconds : MultiHitCutSeconds;
        session.NextChainUsesSecondClip = commandName == "attack_play1";
        var animScale = MathF.Max(1f, MeiLinCommandVfxCoordinator.GetAttackAnimTimeScale());
        var rawDuration = MathF.Max(0.45f, MeiLinCommandVfxCoordinator.GetCommandDurationSeconds(commandName));
        var scaledPlayDuration = rawDuration / animScale;

        if (!isFinalSegment)
        {
            session.Chain.Begin();
            var version = session.Version;
            var abandonedHold = scaledPlayDuration + AbandonedSegmentReturnPadSeconds * pace;
            StartPositionLock(caster, version, session.AttackGlobalPosition, abandonedHold + 0.1f);
            _ = ReturnAfterDelayAsync(
                caster,
                version,
                abandonedHold,
                interruptedCommandName: commandName);
            return;
        }

        // A replay runs inside OnPlayWrapper, without a second entry in the action queue.
        // Keep the same bounded return waiter in case the next play fizzles.
        if (hasFollowingPlay && session.CurrentTarget is { IsAlive: true })
            session.PendingAttackRequested = true;
        session.Chain.Begin();
        var finalVersion = session.Version;
        var finalHold = MathF.Max(MinimumFinalReturnHoldSeconds, scaledPlayDuration + ReturnPadSeconds * pace);
        StartPositionLock(caster, finalVersion, session.AttackGlobalPosition, finalHold + 0.05f);
        _ = ReturnAfterDelayAsync(caster, finalVersion, finalHold);
    }

    public static void ForceReturnSoon(Creature caster, float delaySeconds = 0.04f, string? interruptedCommandName = null)
    {
        if (!string.IsNullOrWhiteSpace(interruptedCommandName))
            MeiLinBattleAnimationService.AbortActiveAttack(caster);

        if (!Sessions.TryGetValue(caster, out var session) || !session.Teleported)
            return;

        session.Chain.Begin();
        _ = ReturnAfterDelayAsync(caster, session.Version, delaySeconds, interruptedCommandName);
    }

    private static async Task ReturnAfterDelayAsync(
        Creature caster,
        int version,
        float seconds,
        string? interruptedCommandName = null)
    {
        MovementSession? session = null;
        try
        {
            if (seconds > 0f)
                await Cmd.CustomScaledWait(MathF.Max(0.01f, seconds), MathF.Max(0.01f, seconds));

            if (!Sessions.TryGetValue(caster, out session) ||
                !session.Teleported ||
                session.Version != version)
            {
                return;
            }

            // If another attack card is already queued in ActionQueueSet (or starting), hold position
            // so MeiLin chains directly into the next attack instead of teleporting back and forth.
            var canReturn = await session.Chain.TryBeginReturnAsync(version,
                MaxChainDeferSeconds, ChainDeferStepSeconds,
                () => session.Teleported && ReferenceEquals(session.CombatState, caster.CombatState),
                () => NextAction(caster, session),
                async step =>
                {
                    StartPositionLock(caster, version, session.AttackGlobalPosition, step + 0.05f);
                    await Cmd.CustomScaledWait(step, step);
                });
            if (!canReturn || session.Version != version)
                return;

            if (!string.IsNullOrWhiteSpace(interruptedCommandName))
                MeiLinBattleAnimationService.AbortActiveAttack(caster);

            var room = NCombatRoom.Instance;
            NCreature? casterNode = null;
            try
            {
                casterNode = room?.GetCreatureNode(caster);
            }
            catch
            {
                casterNode = null;
            }

            if (casterNode == null || !GodotObject.IsInstanceValid(casterNode))
            {
                ResetSession(session);
                return;
            }

            var model = GetModelRoot(casterNode);
            var origin = session.HasOrigin ? session.OriginGlobalPosition : model.GlobalPosition;

            var endCommand = interruptedCommandName ?? session.LastSwing;
            session.Returning = true;
            PlayMovementEffect(GetCreatureFootAnchor(casterNode), CznCue.DashTargetMove);
            MainFile.Logger.Info($"[MeiLinMove] Teleport return to origin. origin={origin}");

            CancelActiveTween(session);
            RestoreAlpha(model, session);
            RestoreLayer(casterNode, session);
            ResetSession(session);

            model.GlobalPosition = origin;
            PlayMovementEffect(GetCreatureFootAnchor(casterNode), CznCue.DashPlayerArrive);

            if (!string.IsNullOrWhiteSpace(endCommand))
                MeiLinCommandVfxCoordinator.QueueAttackEndToIdle(caster, endCommand);
        }
        catch (Exception ex)
        {
            MainFile.Logger.Info($"[MeiLinMove] Return failed. ex={ex.GetType().Name}: {ex.Message}");
            if (session != null && session.Version == version)
            {
                CancelActiveTween(session);
                ResetSession(session);
            }
        }
    }

    private static async Task<bool> RunMotionTweenAsync(
        NCreature casterNode,
        Node2D model,
        MovementSession session,
        int version,
        Vector2 destination,
        float durationSeconds,
        bool returning)
    {
        if (!GodotObject.IsInstanceValid(casterNode) || !GodotObject.IsInstanceValid(model))
            return false;

        return await session.Motion.DashAsync(model, destination, durationSeconds,
            DashFadeSeconds, TravelAlphaMultiplier,
            () => session.Version == version && GodotObject.IsInstanceValid(casterNode) &&
                  casterNode.IsInsideTree() && !casterNode.IsQueuedForDeletion(), returning);
    }

    private static void TryPlayDashReadyAnimation(NCreature casterNode)
    {
        try
        {
            var spine = casterNode.Visuals?.SpineBody;
            if (spine != null && spine.HasAnimation("attack_ready"))
                spine.GetAnimationState()?.SetAnimation("attack_ready", loop: false);
        }
        catch
        {
        }
    }

    private static void CancelActiveTween(MovementSession session)
    {
        session.Motion.Cancel();
    }

    private static void RestoreAlpha(Node2D model, MovementSession session)
    {
        var color = model.Modulate;
        color.A = session.HasOriginalAlpha ? session.OriginalAlpha : 1f;
        model.Modulate = color;
    }

    private static async void StartPositionLock(Creature caster, int version, Vector2 position, float seconds)
    {
        try
        {
            var endTicks = Time.GetTicksMsec() + (ulong)MathF.Round(MathF.Max(0.01f, seconds) * 1000f);
            while (Time.GetTicksMsec() < endTicks)
            {
                if (!Sessions.TryGetValue(caster, out var session) ||
                    !session.Teleported ||
                    session.Returning ||
                    session.Version != version)
                {
                    return;
                }

                var room = NCombatRoom.Instance;
                var casterNode = room?.GetCreatureNode(caster);
                if (casterNode == null || !GodotObject.IsInstanceValid(casterNode))
                    return;

                GetModelRoot(casterNode).GlobalPosition = position;
                var tree = casterNode.GetTree();
                if (tree == null || !GodotObject.IsInstanceValid(tree))
                    return;

                await casterNode.ToSignal(tree, SceneTree.SignalName.ProcessFrame);
            }
        }
        catch
        {
        }
    }

    private static bool TryGetRoomAndNodes(
        Creature caster,
        Creature target,
        out NCombatRoom room,
        out NCreature casterNode,
        out NCreature targetNode)
    {
        room = null!;
        casterNode = null!;
        targetNode = null!;

        var currentRoom = NCombatRoom.Instance;
        if (currentRoom == null)
            return false;

        NCreature? currentCasterNode;
        NCreature? currentTargetNode;
        try
        {
            currentCasterNode = currentRoom.GetCreatureNode(caster);
            currentTargetNode = currentRoom.GetCreatureNode(target);
        }
        catch
        {
            return false;
        }

        if (currentCasterNode == null ||
            currentTargetNode == null ||
            !GodotObject.IsInstanceValid(currentCasterNode) ||
            !GodotObject.IsInstanceValid(currentTargetNode))
        {
            return false;
        }

        room = currentRoom;
        casterNode = currentCasterNode;
        targetNode = currentTargetNode;
        return casterNode != null &&
               targetNode != null &&
               GodotObject.IsInstanceValid(casterNode) &&
               GodotObject.IsInstanceValid(targetNode);
    }

    private static void PlayMovementEffect(Vector2 footGlobalPosition, CznCue phase)
    {
        if (!MeiLinModConfig.UseCombatEffects || footGlobalPosition == Vector2.Zero)
            return;

        try
        {
            var room = NCombatRoom.Instance;
            var parent = room?.CombatVfxContainer;
            if (parent == null || !GodotObject.IsInstanceValid(parent))
                return;

            CznPresentation.TryPlayDashStepAt(phase, parent, footGlobalPosition, out _,
                new() { Scale = MovementEffectScale, Volume = 0.5f });
        }
        catch (Exception ex)
        {
            MainFile.Logger.Info($"[MeiLinMove] Movement VFX failed. phase={phase}, ex={ex.GetType().Name}: {ex.Message}");
        }
    }

    private static Vector2 ComputeDesiredGlobalPositionByFoot(
        NCreature casterNode,
        Vector2 targetFoot,
        float distance,
        CombatSide side)
    {
        var casterFoot = GetCreatureFootAnchor(casterNode);
        return Snap(CznCombatMotion.ApproachPosition(GetModelRoot(casterNode).GlobalPosition,
            casterFoot, targetFoot, distance, side == CombatSide.Player));
    }

    private static Vector2 GetCreatureFootAnchor(NCreature creatureNode)
    {
        var markerPosition = TryGetEffectMarkerPosition(creatureNode, FootEffectMarkerName);
        if (markerPosition != null)
            return markerPosition.Value;

        try
        {
            var hitbox = creatureNode.Hitbox;
            if (hitbox != null && GodotObject.IsInstanceValid(hitbox))
            {
                var rect = hitbox.GetGlobalRect();
                return new Vector2(rect.Position.X + rect.Size.X * 0.5f, rect.Position.Y + rect.Size.Y);
            }
        }
        catch
        {
        }

        try
        {
            return creatureNode.VfxSpawnPosition;
        }
        catch
        {
            return Vector2.Zero;
        }
    }

    private static Vector2? TryGetEffectMarkerPosition(NCreature creatureNode, string markerName)
    {
        try
        {
            Node2D? visualsRoot = creatureNode.Visuals;
            if (visualsRoot != null && GodotObject.IsInstanceValid(visualsRoot))
            {
                var marker = visualsRoot.GetNodeOrNull<Marker2D>($"ModelRoot/Visuals/{markerName}");
                if (marker != null && GodotObject.IsInstanceValid(marker))
                    return marker.GlobalPosition;

                marker = visualsRoot.GetNodeOrNull<Marker2D>($"%{markerName}");
                if (marker != null && GodotObject.IsInstanceValid(marker))
                    return marker.GlobalPosition;
            }
        }
        catch
        {
        }

        try
        {
            var marker = creatureNode.GetNodeOrNull<Marker2D>($"%{markerName}");
            if (marker != null && GodotObject.IsInstanceValid(marker))
                return marker.GlobalPosition;
        }
        catch
        {
        }

        return null;
    }

    private static void RaiseAboveEnemies(NCreature casterNode, NCreature targetNode, MovementSession session)
    {
        try
        {
            var model = GetModelRoot(casterNode);
            if (!session.HasOriginalLayer)
            {
                session.HasOriginalLayer = true;
                session.OriginalZIndex = model.ZIndex;
                session.OriginalZAsRelative = model.ZAsRelative;
            }

            model.ZAsRelative = false;
            model.ZIndex = Math.Clamp(Math.Max(casterNode.ZIndex, targetNode.ZIndex) + 1, -4096, 4096);
        }
        catch
        {
        }
    }

    private static void RestoreLayer(NCreature casterNode, MovementSession session)
    {
        if (!session.HasOriginalLayer)
            return;

        try
        {
            var model = GetModelRoot(casterNode);
            model.ZAsRelative = session.OriginalZAsRelative;
            model.ZIndex = session.OriginalZIndex;
        }
        catch
        {
        }
    }

    private static Vector2 Snap(Vector2 pos)
    {
        return new Vector2(Mathf.Round(pos.X), Mathf.Round(pos.Y));
    }

    internal static Node2D GetModelRoot(NCreature creatureNode) =>
        creatureNode.Visuals.GetNodeOrNull<Node2D>("ModelRoot") ?? creatureNode.Body;

    private static CznQueuedActionKind NextAction(Creature caster, MovementSession session)
    {
        if (session.PendingAttackRequested && session.CurrentTarget is { IsAlive: true })
            return CznQueuedActionKind.LocalAttack;

        try
        {
            var queueSet = RunManager.Instance?.ActionQueueSet;
            if (queueSet == null || queueSet.IsEmpty)
                return CznQueuedActionKind.None;

            return CznCombatQueue.ClassifyReady(queueSet.GetReadyAction(), caster.Player?.NetId);
        }
        catch
        {
            return CznQueuedActionKind.Unknown;
        }
    }

    private static void ResetSession(MovementSession session)
    {
        CancelActiveTween(session);
        session.OriginModel = null;
        session.HasOrigin = false;
        session.Teleported = false;
        session.Returning = false;
        session.PendingAttackRequested = false;
        session.NextChainUsesSecondClip = false;
        session.LastSwing = null;
        session.CurrentTarget = null;
        session.OriginGlobalPosition = Vector2.Zero;
        session.AttackGlobalPosition = Vector2.Zero;
        session.HasOriginalLayer = false;
        session.OriginalZIndex = 0;
        session.OriginalZAsRelative = true;
        session.HasOriginalAlpha = false;
        session.OriginalAlpha = 1f;
        session.Chain.Cancel();
    }
}
