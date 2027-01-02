using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;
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
        public bool HasFollowingPlay { get; init; }
    }

    private sealed class AttackState(ICombatState? combat)
    {
        public readonly ICombatState? Combat = combat;
        public Creature? Target;
        public Creature? ActiveTarget;
        public int PendingHits;
        public bool HasFollowingPlay;
        public IReadOnlyList<string> Commands = Array.Empty<string>();
        public int Index;
        public long LastSegment;

        public void Abort()
        {
            ActiveTarget = null;
            Commands = Array.Empty<string>();
            Index = 0;
        }

        public void ClearPending()
        {
            Target = null;
            PendingHits = 0;
            HasFollowingPlay = false;
        }

        public int TakeHits()
        {
            int hits = Math.Max(1, PendingHits);
            PendingHits = 0;
            return hits;
        }
    }

    private static readonly object Sync = new();
    private static readonly ConditionalWeakTable<Creature, AttackState> Actors = new();
    // Compatibility for callers that set hits or target without passing an actor.
    // Production card and movement hooks always use the explicit caster.
    private static Creature? _lastCaster;
    private static AttackState _unbound = new(null);

    private static AttackState For(Creature? caster)
    {
        if (caster == null) return _unbound;
        if (Actors.TryGetValue(caster, out var current) && ReferenceEquals(current.Combat, caster.CombatState))
            return current;
        var state = new AttackState(caster.CombatState);
        Actors.AddOrUpdate(caster, state);
        return state;
    }

    public static void PrepareNextAttackHits(int hitCount)
    {
        lock (Sync)
            For(_lastCaster).PendingHits = Math.Max(1, hitCount);
    }

    public static void PrepareNextAttackHits(Creature caster, int hitCount)
    {
        ArgumentNullException.ThrowIfNull(caster);
        lock (Sync)
        {
            _lastCaster = caster;
            For(caster).PendingHits = Math.Max(1, hitCount);
        }
    }

    public static int ConsumeNextAttackHits()
    {
        lock (Sync)
            return For(_lastCaster).TakeHits();
    }

    public static void PrepareNextAttackContext(Creature? caster, Creature? target) =>
        PrepareNextAttackContext(caster, target, hasFollowingPlay: false);

    internal static void PrepareNextAttackContext(Creature? caster, Creature? target, bool hasFollowingPlay)
    {
        lock (Sync)
        {
            var state = For(caster);
            // A new card can start before the interrupted multi-hit return timer runs.
            state.Abort();
            if (!ReferenceEquals(state.Target, target)) state.PendingHits = 0;
            state.Target = target;
            state.HasFollowingPlay = hasFollowingPlay;
            _lastCaster = caster;
            if (caster != null)
            {
                // Duplicate card hooks can repeat the same context after hit preparation.
                if (_unbound.PendingHits > 0) state.PendingHits = _unbound.PendingHits;
                _unbound.ClearPending();
            }
        }
    }

    public static void PrepareNextAttackTarget(Creature? target)
    {
        lock (Sync)
            For(_lastCaster).Target = target;
    }

    public static void ClearPendingContext(Creature? caster = null)
    {
        lock (Sync)
        {
            if (caster == null)
            {
                foreach (var pair in Actors)
                    pair.Value.ClearPending();
                _unbound = new(null);
            }
            else if (Actors.TryGetValue(caster, out var state))
                state.ClearPending();
        }
    }

    internal static void ForgetActor(Creature caster)
    {
        lock (Sync)
        {
            Actors.Remove(caster);
            if (ReferenceEquals(_lastCaster, caster)) _lastCaster = null;
        }
    }

    public static void ResetCombatState()
    {
        lock (Sync)
        {
            Actors.Clear();
            _lastCaster = null;
            _unbound = new(null);
        }
    }

    public static Creature? ConsumeNextAttackCaster()
    {
        lock (Sync)
            return _lastCaster;
    }

    public static Creature? ConsumeNextAttackTarget()
    {
        lock (Sync)
            return For(_lastCaster).Target;
    }

    public static AttackSegment ConsumeNextAttackSegment(Creature caster) => ConsumeNextAttackSegment(caster, null);

    internal static AttackSegment ConsumeNextAttackSegment(Creature caster, Creature? commandTarget)
    {
        lock (Sync)
        {
            var state = For(caster);
            if (_lastCaster == null)
            {
                if (_unbound.PendingHits > 0) state.PendingHits = _unbound.TakeHits();
                if (_unbound.Target != null) state.Target = _unbound.Target;
                _unbound.Target = null;
            }
            _lastCaster = caster;
            long now = Environment.TickCount64;
            if (state.Index >= state.Commands.Count || now - state.LastSegment >= 10_000)
            {
                int hits = state.TakeHits();
                bool second = MeiLinAttackMovementController.ConsumeNextChainClipUsesSecond(caster);
                state.ActiveTarget = state.Target;
                state.Commands = BuildAttackCommands(hits, second);
                state.Index = 0;
            }

            state.LastSegment = now;
            int index = state.Index++;
            return new AttackSegment
            {
                Command = state.Commands[index],
                // A redirected hit only changes this swing. Keep the card target for later manual triggers.
                Target = ValidateTargetInCombat(commandTarget ?? state.ActiveTarget, state.Combat),
                RemainingSegments = state.Commands.Count - state.Index,
                IsFirstSegment = index == 0,
                HasFollowingPlay = state.HasFollowingPlay
            };
        }
    }

    public static void AbortActiveAttack(Creature? caster)
    {
        lock (Sync)
        {
            if (caster == null)
            {
                foreach (var pair in Actors) pair.Value.Abort();
            }
            else if (Actors.TryGetValue(caster, out var state))
                state.Abort();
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
