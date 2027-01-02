using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Entities.Creatures;
using Animation = MeiLinMod.MeiLinModCode.Character.MeiLinBattleAnimationService;

var combat = new Battle();
var a = new Creature(combat);
var b = new Creature(combat);
var left = new Creature(combat);
var right = new Creature(combat);

static void Segment(Creature caster, Creature? target, string clip, int remaining, bool first)
{
    var result = Animation.ConsumeNextAttackSegment(caster);
    if (result.Target != target || result.Command != clip || result.RemainingSegments != remaining || result.IsFirstSegment != first)
        throw new InvalidOperationException($"Expected {clip} remaining={remaining} first={first}. Got {result.Command} remaining={result.RemainingSegments} first={result.IsFirstSegment} targetMatches={result.Target == target}");
}

Animation.PrepareNextAttackContext(a, left);
Animation.PrepareNextAttackHits(5);
Animation.PrepareNextAttackContext(b, right);
Animation.PrepareNextAttackHits(2);
Segment(a, left, "attack_play1", 4, true);
Segment(b, right, "attack_play1", 1, true);
Segment(a, left, "attack_play2", 3, false);
Animation.AbortActiveAttack(b);
Segment(a, left, "attack_play1", 2, false);
Segment(a, left, "attack_play2", 1, false);
Segment(a, left, "u2_attack_play", 0, false);
Animation.PrepareNextAttackContext(b, left);
Segment(b, left, "attack_play1", 0, true);
Console.WriteLine("PASS pending and active sequences, single actor abort and finisher");

Animation.PrepareNextAttackContext(a, left);
Animation.PrepareNextAttackContext(b, right);
Animation.PrepareNextAttackHits(a, 3);
Animation.PrepareNextAttackHits(b, 2);
Animation.PrepareNextAttackContext(b, right);
Animation.ClearPendingContext(a);
Segment(a, null, "attack_play1", 0, true);
Segment(b, right, "attack_play1", 1, true);
Animation.PrepareNextAttackContext(b, left);
b.StartWithSecond = true;
Segment(b, left, "attack_play2", 0, true);
b.StartWithSecond = false;
Console.WriteLine("PASS scoped hit count, cancellation, replacement and chained single hit");

Animation.PrepareNextAttackContext(a, left);
Animation.PrepareNextAttackHits(a, 3);
Segment(a, left, "attack_play1", 2, true);
var redirected = Animation.ConsumeNextAttackSegment(a, right);
if (redirected.Target != right || redirected.Command != "attack_play2" || redirected.RemainingSegments != 1)
    throw new InvalidOperationException("Redirected hit lost its target or combo position");
Segment(a, left, "attack_play1", 0, false);
Console.WriteLine("PASS redirected swing leaves subsequent card target and combo intact");

foreach (bool next in new[] { true, true, false })
{
    Animation.PrepareNextAttackContext(a, left, next);
    var segment = Animation.ConsumeNextAttackSegment(a);
    if (segment.HasFollowingPlay != next || segment.Command != (a.StartWithSecond ? "attack_play2" : "attack_play1"))
        throw new InvalidOperationException("Replay lost its continuation or alternating swing");
    a.StartWithSecond = segment.Command == "attack_play1";
}
Animation.PrepareNextAttackContext(a, left);
Animation.PrepareNextAttackHits(a, 4);
Segment(a, left, "attack_play2", 3, true);
Segment(a, left, "attack_play1", 2, false);
Segment(a, left, "attack_play2", 1, false);
Segment(a, left, "u2_attack_play", 0, false);
a.StartWithSecond = false;
Console.WriteLine("PASS same-card 1/2/1 into multi-hit 2/1/2 and finisher");

Animation.PrepareNextAttackContext(a, left);
Animation.PrepareNextAttackHits(a, 2);
Animation.PrepareNextAttackContext(b, right);
Animation.PrepareNextAttackHits(b, 3);
Segment(a, left, "attack_play1", 1, true);
Segment(b, right, "attack_play1", 2, true);
Animation.ForgetActor(b);
Segment(b, null, "attack_play1", 0, true);
Segment(a, left, "attack_play2", 0, false);
Animation.PrepareNextAttackContext(a, left);
Animation.PrepareNextAttackHits(a, 5);
Segment(a, left, "attack_play1", 4, true);
a.CombatState = new Battle();
Segment(a, null, "attack_play1", 0, true);
Animation.PrepareNextAttackContext(a, right);
Segment(a, null, "attack_play1", 0, true);
Console.WriteLine("PASS death, cross-room actor reuse and invalid target");

Animation.ResetCombatState();
Animation.PrepareNextAttackHits(2);
Animation.PrepareNextAttackTarget(right);
Segment(b, right, "attack_play1", 1, true);
Animation.ResetCombatState();
Segment(b, null, "attack_play1", 0, true);
Console.WriteLine("PASS legacy unbound calls and combat reset");

namespace MegaCrit.Sts2.Core.Combat
{
    public interface ICombatState { }
    internal sealed class Battle : ICombatState { }
}
namespace MegaCrit.Sts2.Core.Entities.Creatures
{
    public sealed class Creature(ICombatState combat)
    {
        public ICombatState CombatState { get; set; } = combat;
        public bool StartWithSecond { get; set; }
    }
}
namespace MegaCrit.Sts2.Core.Nodes.Rooms
{
    public sealed class NCombatRoom
    {
        public static NCombatRoom? Instance => null;
        public object? GetCreatureNode(Creature target) => null;
    }
}
namespace MeiLinMod.MeiLinModCode.Vfx
{
    public static class MeiLinAttackMovementController
    {
        public static bool ConsumeNextChainClipUsesSecond(Creature caster) => caster.StartWithSecond;
    }
}
