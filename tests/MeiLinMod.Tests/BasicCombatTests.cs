using MegaCrit.Sts2.Core.Models.Monsters;
using cznlib.Presentation;
using HarmonyLib;
using MegaCrit.Sts2.Core.Combat.History;
using MegaCrit.Sts2.Core.Commands;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.GameActions.Multiplayer;
using MegaCrit.Sts2.Core.Nodes.Vfx;
using MegaCrit.Sts2.Core.ValueProps;
using MeiLinCharacter = MeiLinMod.MeiLinModCode.Character.MeiLinMod;
using MeiLinMod.MeiLinModCode.Cards;
using MeiLinMod.MeiLinModCode.Mechanics.CardHoldOverlay;
using MegaCrit.Sts2.Core.Entities.Cards;
using TestTheSpire;
using Xunit;

namespace MeiLinMod.Tests;

public sealed class BasicCombatTests : CombatTestSuite
{
    protected override void ConfigureBattle(CombatTestBattleBuilder battle)
    {
        battle
            .Player<MeiLinCharacter>()
            .AddEnemy<BigDummy>()
            .WithSeed("meilinmod-basic-smoke");
    }

    [Fact]
    public async Task Native_attack_feedback_is_installed_once_and_waits_for_a_confirmed_impact()
    {
        await Play(await AddToHand<StrikeMeilin>(), EnemyAt(0));
        var number = AccessTools.Method(typeof(NDamageNumVfx), nameof(NDamageNumVfx.Create),
            [typeof(Creature), typeof(DamageResult)]);
        Assert.Single(Harmony.GetPatchInfo(number)!.Postfixes, p => p.owner == "cznlib.damage_numbers");
        var spark = AccessTools.Method(typeof(NHitSparkVfx), "Create", [typeof(Creature), typeof(bool)]);
        Assert.Single(Harmony.GetPatchInfo(spark)!.Prefixes, p => p.owner == "cznlib.native_vfx");
        var profiles = (IReadOnlyDictionary<string, CznFeedbackProfile>)
            AccessTools.Field(typeof(CznNativeFeedback), "Profiles").GetValue(null)!;
        var profile = profiles["MeiLinMod/meilin"];
        Assert.True(profile.CinematicDamageNumbers);
        Assert.Null(profile.DamageNumberLayer);
        Assert.True(profile.SuppressNativeShake);
        Assert.NotNull(profile.OnImpact);
        Assert.Null(CznAttackContext.Current);
        Assert.False(profile.CanReplace(null!));
    }

    [Fact]
    public async Task Resolved_damage_routes_player_and_enemy_shields_without_changing_hp_or_block_math()
    {
        await Play(await AddToHand<DefendMeilin>());
        var history = AccessTools.Method(typeof(CombatHistory), nameof(CombatHistory.DamageReceived));
        Assert.Single(Harmony.GetPatchInfo(history)!.Postfixes, patch => patch.owner == "cznlib.damage_feedback");
        var owner = AccessTools.Method(typeof(CznNativeFeedback), "DamageOwner");
        var player = Player.Creature;
        var enemy = EnemyAt(0);
        var context = new BlockingPlayerChoiceContext();
        object? Route(Creature target, Creature? dealer, DamageResult result) =>
            owner.Invoke(null, [player.CombatState, target, dealer, result]);

        int hp = player.CurrentHp;
        int initial = player.Block;
        Assert.True(initial > 1);
        var absorbed = Assert.Single(await CreatureCmd.Damage(context, player, 1m, ValueProp.Move, enemy));
        Assert.Same(player, Route(player, enemy, absorbed));
        Assert.False(absorbed.WasBlockBroken);
        Assert.Equal(initial - 1, player.Block);
        Assert.Equal(hp, player.CurrentHp);
        var broken = Assert.Single(await CreatureCmd.Damage(context, player, player.Block + 2, ValueProp.Move, enemy));
        Assert.Same(player, Route(player, enemy, broken));
        Assert.True(broken.WasBlockBroken);
        Assert.Equal(0, player.Block);
        Assert.Equal(hp - 2, player.CurrentHp);
        Assert.Null(Route(player, null, broken));
        Assert.Null(Route(player, player, broken));
        Assert.Null(Route(enemy, player, broken));
        Assert.Null(Route(player, enemy, new(player, ValueProp.Move)));
        Assert.Null(Route(player, enemy, new(player, ValueProp.SkipHurtAnim) { UnblockedDamage = 1 }));

        await CreatureCmd.GainBlock(enemy, 3m, ValueProp.Move, null);
        var blocked = Assert.Single(await CreatureCmd.Damage(context, enemy, 1m, ValueProp.Move, player));
        Assert.Same(player, Route(enemy, player, blocked));
        Assert.Equal(2, enemy.Block);
        var bare = Assert.Single(await CreatureCmd.Damage(context, enemy, 1m, ValueProp.Unblockable, player));
        Assert.Null(Route(enemy, player, bare));
    }

    [Fact]
    public async Task StrikeMeilin_deals_six_damage()
    {
        var enemy = EnemyAt(0);
        var hpBefore = enemy.CurrentHp;
        var strike = await AddToHand<StrikeMeilin>();

        await Play(strike, enemy);

        Assert.Equal(hpBefore - 6, enemy.CurrentHp);
    }

    [Fact]
    public async Task DefendMeilin_is_basic_defend_and_can_be_played()
    {
        var defend = await AddToHand<DefendMeilin>();

        Assert.True(MeiLinTarget.EntryEquals(defend.Id.Entry, "MEILINMOD_DEFEND_MEILIN"));
        Assert.True(BasicStrikeDefendHelper.IsBasicDefend(defend));

        await Play(defend);
    }

    [Fact]
    public async Task HuiGuiJiBenGong_generates_four_strikes_and_four_defends()
    {
        var drawPile = PileType.Draw.GetPile(Player);
        var strikeCountBefore = drawPile.Cards.Count(BasicStrikeDefendHelper.IsBasicStrike);
        var defendCountBefore = drawPile.Cards.Count(BasicStrikeDefendHelper.IsBasicDefend);
        var card = await AddToHand<HuiGuiJiBenGong>();

        await Play(card);

        Assert.Equal(strikeCountBefore + 4, drawPile.Cards.Count(BasicStrikeDefendHelper.IsBasicStrike));
        Assert.Equal(defendCountBefore + 4, drawPile.Cards.Count(BasicStrikeDefendHelper.IsBasicDefend));
    }
}
