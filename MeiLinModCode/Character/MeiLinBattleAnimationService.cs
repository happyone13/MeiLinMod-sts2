using System;
using System.Collections.Generic;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.Nodes.Rooms;
using MeiLinMod.MeiLinModCode.Vfx;

namespace MeiLinMod.MeiLinModCode.Character;

public static class MeiLinBattleAnimationService
{
    public sealed class AttackSegment
    {
        public required string Command { get; init; }
        public Creature? Target { get; init; }
        public int RemainingSegments { get; init; }
        public bool IsFirstSegment { get; init; }
    }

    private static readonly object Sync = new();
    private static readonly Queue<string> ActiveAttackCommands = new();

    private static int _pendingAttackHits;
    private static bool _hasPendingContext;
    private static Creature? _pendingAttackCaster;
    private static Creature? _pendingAttackTarget;
    private static ICombatState? _pendingCombatState;

    private static Creature? _activeAttackCaster;
    private static Creature? _activeAttackTarget;
    private static ICombatState? _activeCombatState;
    private static int _activeAttackTotalSegments;
    private static DateTime _activeAttackExpiresUtc = DateTime.MinValue;

    private static Creature? _lastAttackCaster;
    private static Creature? _lastAttackTarget;
    private static ICombatState? _lastCombatState;

    public static void PrepareNextAttackHits(int hitCount)
    {
        lock (Sync)
        {
            _pendingAttackHits = Math.Max(1, hitCount);
        }
    }

    public static int ConsumeNextAttackHits()
    {
        lock (Sync)
        {
            int hits = _pendingAttackHits > 0 ? _pendingAttackHits : 1;
            _pendingAttackHits = 0;
            return hits;
        }
    }

    /// <summary>
    /// Records the latest pending attack context (overwriting any unconsumed stale entry
    /// from duplicate hooks or UG/UX cinematics that bypassed normal TriggerAnim).
    /// </summary>
    public static void PrepareNextAttackContext(Creature? caster, Creature? target)
    {
        lock (Sync)
        {
            _hasPendingContext = true;
            _pendingAttackCaster = caster;
            _pendingAttackTarget = target;
            _pendingCombatState = caster?.CombatState ?? target?.CombatState;
            _lastAttackCaster = caster;
            _lastAttackTarget = target;
            _lastCombatState = _pendingCombatState;
        }
    }

    public static void PrepareNextAttackTarget(Creature? target)
    {
        lock (Sync)
        {
            _hasPendingContext = true;
            _pendingAttackTarget = target;
            _pendingCombatState = target?.CombatState ?? _pendingCombatState;
            _lastAttackTarget = target;
            _lastCombatState = _pendingCombatState;
        }
    }

    public static void ClearPendingContext(Creature? caster = null)
    {
        lock (Sync)
        {
            if (caster != null && _pendingAttackCaster != null && !ReferenceEquals(_pendingAttackCaster, caster))
                return;

            _hasPendingContext = false;
            _pendingAttackHits = 0;
            _pendingAttackCaster = null;
            _pendingAttackTarget = null;
            _pendingCombatState = null;
        }
    }

    public static void ResetCombatState()
    {
        lock (Sync)
        {
            ActiveAttackCommands.Clear();
            _pendingAttackHits = 0;
            _hasPendingContext = false;
            _pendingAttackCaster = null;
            _pendingAttackTarget = null;
            _pendingCombatState = null;
            _activeAttackCaster = null;
            _activeAttackTarget = null;
            _activeCombatState = null;
            _activeAttackTotalSegments = 0;
            _activeAttackExpiresUtc = DateTime.MinValue;
            _lastAttackCaster = null;
            _lastAttackTarget = null;
            _lastCombatState = null;
        }
    }

    public static Creature? ConsumeNextAttackCaster()
    {
        lock (Sync)
        {
            return _hasPendingContext ? _pendingAttackCaster : _lastAttackCaster;
        }
    }

    public static Creature? ConsumeNextAttackTarget()
    {
        lock (Sync)
        {
            return _hasPendingContext ? _pendingAttackTarget : _lastAttackTarget;
        }
    }

    public static AttackSegment ConsumeNextAttackSegment(Creature caster)
    {
        lock (Sync)
        {
            var now = DateTime.UtcNow;
            var combatState = caster.CombatState;

            if (ActiveAttackCommands.Count == 0 ||
                !ReferenceEquals(_activeAttackCaster, caster) ||
                !ReferenceEquals(_activeCombatState, combatState) ||
                now >= _activeAttackExpiresUtc)
            {
                var totalHits = _pendingAttackHits > 0 ? _pendingAttackHits : 1;
                _pendingAttackHits = 0;

                var startWithSecond = totalHits == 1 && MeiLinAttackMovementController.ConsumeNextChainClipUsesSecond(caster);
                ActiveAttackCommands.Clear();
                foreach (var command in BuildAttackCommands(totalHits, startWithSecond))
                    ActiveAttackCommands.Enqueue(command);

                _activeAttackTotalSegments = ActiveAttackCommands.Count;
                _activeAttackCaster = caster;
                _activeCombatState = combatState;

                Creature? resolvedTarget = null;
                if (_hasPendingContext && ReferenceEquals(_pendingCombatState, combatState))
                {
                    resolvedTarget = ValidateTargetInCombat(_pendingAttackTarget, combatState);
                }
                else if (ReferenceEquals(_lastCombatState, combatState))
                {
                    resolvedTarget = ValidateTargetInCombat(_lastAttackTarget, combatState);
                }

                _hasPendingContext = false;
                _pendingAttackCaster = null;
                _pendingAttackTarget = null;
                _pendingCombatState = null;

                _activeAttackTarget = resolvedTarget;
                _lastAttackCaster = caster;
                _lastAttackTarget = resolvedTarget;
                _lastCombatState = combatState;
            }

            _activeAttackExpiresUtc = now.AddSeconds(10);
            var remainingBeforeDequeue = ActiveAttackCommands.Count;
            var nextCommand = ActiveAttackCommands.Count > 0 ? ActiveAttackCommands.Dequeue() : "attack_play1";
            var remaining = ActiveAttackCommands.Count;
            if (remaining == 0)
                _activeAttackExpiresUtc = now.AddSeconds(0.5);

            return new AttackSegment
            {
                Command = nextCommand,
                Target = ValidateTargetInCombat(_activeAttackTarget, combatState),
                RemainingSegments = remaining,
                IsFirstSegment = remainingBeforeDequeue == _activeAttackTotalSegments
            };
        }
    }

    public static void AbortActiveAttack(Creature? caster)
    {
        lock (Sync)
        {
            if (caster != null && !ReferenceEquals(_activeAttackCaster, caster))
                return;

            ActiveAttackCommands.Clear();
            _activeAttackCaster = null;
            _activeAttackTarget = null;
            _activeCombatState = null;
            _activeAttackTotalSegments = 0;
            _activeAttackExpiresUtc = DateTime.MinValue;
        }
    }

    public static IReadOnlyList<string> BuildAttackCommands(int hitCount, bool startWithSecond = false)
    {
        int totalHits = Math.Max(1, hitCount);
        var commands = new List<string>(totalHits);

        for (int i = 0; i < totalHits; i++)
        {
            if (totalHits > 3 && i == totalHits - 1)
            {
                commands.Add("u2_attack_play");
                continue;
            }

            bool useSecond = ((i % 2 == 1) ^ startWithSecond);
            commands.Add(useSecond ? "attack_play2" : "attack_play1");
        }

        return commands;
    }

    private static Creature? ValidateTargetInCombat(Creature? target, ICombatState? combatState)
    {
        if (target == null || combatState == null)
            return null;

        if (!ReferenceEquals(target.CombatState, combatState))
            return null;

        var room = NCombatRoom.Instance;
        if (room != null)
        {
            try
            {
                if (room.GetCreatureNode(target) == null)
                    return null;
            }
            catch
            {
                return null;
            }
        }

        return target;
    }
}
