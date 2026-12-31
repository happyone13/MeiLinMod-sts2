#if MEILIN_CZNLIB
using System.Runtime.CompilerServices;
using cznlib.Presentation;
using MegaCrit.Sts2.Core.Entities.Creatures;

namespace MeiLinMod.MeiLinModCode.Mechanics.CardHoldOverlay;

internal static class MeiLinPresentation
{
    private static readonly ConditionalWeakTable<Creature, CznPresentationLock> Gates = new();

    private static CznPresentationLock For(Creature actor)
    {
        var gate = Gates.GetOrCreateValue(actor);
        if (actor.IsDead && gate.Stage != CznPresentationStage.Death)
            gate.TryAcquire(CznPresentationStage.Death);
        else if (actor.IsAlive && gate.Stage == CznPresentationStage.Death)
            gate.Reset();
        return gate;
    }

    internal static CznActionLease? BeginAction(Creature? actor)
    {
        if (actor == null) return null;
        var lease = For(actor).TryAcquire(CznPresentationStage.Action, replaceEqual: true);
        lease?.ProtectFor(TimeSpan.FromSeconds(0.1));
        return lease;
    }

    internal static CznActionLease? BeginCinematic(Creature actor) =>
        For(actor).TryAcquire(CznPresentationStage.Cinematic);

    internal static bool CanStandby(Creature? actor) =>
        actor != null && For(actor).Stage == CznPresentationStage.Idle;

    internal static bool CanFinishAttack(Creature actor) =>
        For(actor).Stage <= CznPresentationStage.Action;

    internal static void OnDeath(Creature actor)
    {
        Gates.GetOrCreateValue(actor).TryAcquire(CznPresentationStage.Death);
        Vfx.MeiLinAttackMovementController.CancelMovement(actor);
    }

    internal static void Reset()
    {
        foreach (var pair in Gates)
            pair.Value.Reset();
        Gates.Clear();
    }
}
#endif
