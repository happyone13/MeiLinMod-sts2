using MeiLinMod.MeiLinModCode.Powers;
using cznlib.Presentation;
using MegaCrit.Sts2.Core.GameActions.Multiplayer;
using System.Reflection;
using HarmonyLib;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Commands;
using MegaCrit.Sts2.Core.Commands.Builders;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.Hooks;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Saves;
using MegaCrit.Sts2.Core.Settings;
using MegaCrit.Sts2.Core.Models.Monsters;
using MeiLinMod.MeiLinModCode.Cards;
using MeiLinMod.MeiLinModCode.Mechanics.Settings;
using MeiLinMod.MeiLinModCode.Services;
using MeiLinMod.MeiLinModCode.Vfx;
using TestTheSpire;
using Xunit;
using MeiLinCharacter = MeiLinMod.MeiLinModCode.Character.MeiLinMod;

namespace MeiLinMod.Tests;

public sealed class ReplayAnimationTests : CombatTestSuite
{
    protected override void ConfigureBattle(CombatTestBattleBuilder battle) => battle
        .Player<MeiLinCharacter>().AddEnemy<BigDummy>().WithSeed("meilin-replay-animation");

    [Theory]
    [InlineData(typeof(BaoRan), 1)]
    [InlineData(typeof(CiQuan), 1)]
    [InlineData(typeof(CunJin), 1)]
    [InlineData(typeof(CuoGu), 1)]
    [InlineData(typeof(ErChongTian), 1)]
    [InlineData(typeof(FaJin), 1)]
    [InlineData(typeof(HuoLongJingTian), 1)]
    [InlineData(typeof(HuoYongYuXiaCi), 1)]
    [InlineData(typeof(KaiTian), 1)]
    [InlineData(typeof(LianXie), 1)]
    [InlineData(typeof(LianYun), 6)]
    [InlineData(typeof(QiPoBaFang), 1)]
    [InlineData(typeof(QiZhenShanHe), 1)]
    [InlineData(typeof(RuTao), 1)]
    [InlineData(typeof(ShanDianWuLianBian), 5)]
    [InlineData(typeof(ShanHe), 2)]
    [InlineData(typeof(ShengLongJiao), 1)]
    [InlineData(typeof(ShouJin), 1)]
    [InlineData(typeof(ShuangLongChuHai), 2)]
    [InlineData(typeof(StrikeMeilin), 1)]
    [InlineData(typeof(YanBao), 1)]
    [InlineData(typeof(YanLongJiangLin), 3)]
    [InlineData(typeof(YinSheChuDong), 1)]
    [InlineData(typeof(YiQiHeCheng), 1)]
    [InlineData(typeof(ZhuoMaiZhang), 1)]
    public async Task Actual_play_resolves_the_expected_swings_and_damage_batches(Type modelType, int hits)
    {
        var card = Combat.CreateCard(ModelDb.GetById<CardModel>(ModelDb.GetId(modelType)), Player);
        await CardPileCmd.AddGeneratedCardToCombat(card, PileType.Hand, Player);
        if (card is KaiTian)
            await XiangzuCombatState.GainQi(Player.Creature, 1m, Player.Creature, card);
        if (card is YanLongJiangLin)
            await PowerCmd.Apply<EmberPower>(new BlockingPlayerChoiceContext(), EnemyAt(0), 3m, Player.Creature, card);
        await PlayerCmd.SetEnergy(3m, Player);
        var enemy = EnemyAt(0);
        int hp = enemy.CurrentHp;
        bool previous = MeiLinSharedSettings.UltimateCinematicsEnabled;
        MeiLinSharedSettings.SetUltimateCinematicsEnabled(false, persist: false);
        try
        {
            using var probe = new ReplayProbe(Player.Creature);
            // KaiTian and RuTao can put themselves straight back into the hand.
            if (card is KaiTian or RuTao)
                await EnqueueNetworkAction(new MegaCrit.Sts2.Core.GameActions.PlayCardAction(card, enemy));
            else
                await Play(card, card.TargetType == TargetType.AnyEnemy ? enemy : null);
            var attacks = probe.AttackTriggers.OfType<AttackCommand>()
                .Where(command => command.ModelSource == card)
                .ToArray();
            Assert.Equal(hits, attacks.Length);
            var commands = attacks.Distinct().ToArray();
            // Three energy awakens LianYun (2X) and adds ShanHe's separate area attack.
            Assert.Equal(card is ShanHe ? 2 : 1, commands.Length);
            Assert.All(commands, command => Assert.Same(Player.Creature, command.Attacker));
            var batches = commands.SelectMany(command => command.Results).ToArray();
            Assert.Equal(hits, batches.Length);
            Assert.All(batches, batch => Assert.NotEmpty(batch));
            Assert.True(enemy.CurrentHp < hp, $"{card.Id} did not damage its target");
            Assert.Null(CznAttackContext.CurrentCardAttackFor(Player.Creature));
        }
        finally { MeiLinSharedSettings.SetUltimateCinematicsEnabled(previous, persist: false); }
    }

    [Theory]
    [InlineData("Normal")]
    [InlineData("Fast")]
    [InlineData("Instant")]
    public async Task Multihit_damage_and_command_cleanup_survive_speed_changes(string speed)
    {
        var prefs = SaveManager.Instance.PrefsSave;
        var previous = prefs.FastMode;
        try
        {
            prefs.FastMode = Enum.Parse<FastModeType>(speed);
            await Actual_play_resolves_the_expected_swings_and_damage_batches(typeof(ShanDianWuLianBian), 5);
        }
        finally { prefs.FastMode = previous; }
    }

    [Fact]
    public async Task All_direct_attack_models_expose_the_exact_command_at_the_animation_trigger()
    {
        await Play(await AddToHand<DefendMeilin>());
        var models = typeof(DefendMeilin).Assembly.GetTypes()
            .Where(t => !t.IsAbstract && typeof(MeiLinModCard).IsAssignableFrom(t))
            .Select(t => ModelDb.GetById<CardModel>(ModelDb.GetId(t)))
            .Where(card => card.Type == CardType.Attack).ToArray();
        Assert.Equal(25, models.Length);
        using var probe = new ReplayProbe(Player.Creature);
        var context = new ThrowingPlayerChoiceContext();
        foreach (var model in models)
        {
            var card = Combat.CreateCard(model, Player);
            // Isolate routing from the card's own costs, choices, hit count and cinematics.
            var attack = DamageCmd.Attack(1m).FromCard(card, null);
            if (card.TargetType == TargetType.AllEnemies)
                attack.TargetingAllOpponents(Combat);
            else
            {
                Assert.Equal(TargetType.AnyEnemy, card.TargetType);
                attack.Targeting(EnemyAt(0));
            }
            await attack.Execute(context);
            Assert.Same(attack, probe.AttackTriggers.LastOrDefault());
            Assert.Null(CznAttackContext.CurrentCardAttackFor(Player.Creature));
        }
        Assert.Equal(25, probe.AttackTriggers.Count);
    }

    [Fact]
    public async Task Replays_keep_all_damage_and_replaying_the_card_again_starts_a_new_animation()
    {
        var card = await AddToHand<StrikeMeilin>();
        card.BaseReplayCount = 2;
        decimal hpBefore = EnemyAt(0).CurrentHp;
        decimal damage = card.DynamicVars.Damage.BaseValue;
        using var probe = new ReplayProbe(Player.Creature);

        await Play(card, EnemyAt(0));
        await CardPileCmd.Add(card, PileType.Hand, CardPilePosition.Top);
        await PlayerCmd.SetEnergy(3m, Player);
        await Play(card, EnemyAt(0));

        Assert.Equal(hpBefore - 6m * damage, (decimal)EnemyAt(0).CurrentHp);
        Assert.Equal(new[] { false, true, true, false, true, true }, probe.Plays.Select(p => p.Skip).ToArray());
        Assert.Equal(6, probe.AttackTriggers.Count);
        Assert.All(probe.AttackTriggers, command => Assert.Same(card, command?.ModelSource));
        Assert.Equal(6, probe.AttackerAnimations.Count);
        Assert.All(probe.AttackerAnimations, enabled => Assert.True(enabled));
        Assert.Equal(8, probe.ReplayHitCallbacks.Count);
        Assert.All(probe.ReplayHitCallbacks, cinematic => Assert.False(cinematic));
        Assert.False(MeiLinReplayVisuals.ShouldSkip(Player.Creature));
    }

    [Fact]
    public async Task Auto_played_children_have_their_own_animation_inside_a_replayed_parent()
    {
        await AddToHand<StrikeMeilin>();
        var parent = await AddToHand<ShenGongFangYiTi>();
        parent.BaseReplayCount = 1;
        bool previous = MeiLinSharedSettings.UltimateCinematicsEnabled;
        MeiLinSharedSettings.SetUltimateCinematicsEnabled(false, persist: false);
        try
        {
            using var probe = new ReplayProbe(Player.Creature);
            await Play(parent);
            Assert.Equal(new[] { false, true }, probe.Plays.Where(p => p.Card == parent).Select(p => p.Skip).ToArray());
            var children = probe.Plays.Where(p => p.Card != parent).ToArray();
            Assert.NotEmpty(children);
            Assert.All(children, child => Assert.False(child.Skip));
            Assert.False(MeiLinReplayVisuals.ShouldSkip(Player.Creature));
        }
        finally
        {
            MeiLinSharedSettings.SetUltimateCinematicsEnabled(previous, persist: false);
        }
    }

    private sealed class ReplayProbe : IDisposable
    {
        private static ReplayProbe? _active;
        private readonly Creature _owner;
        private readonly Harmony _harmony = new("MeiLinMod.Tests.ReplayVisualProbe");
        public List<(CardModel Card, bool Skip)> Plays { get; } = [];
        public List<AttackCommand?> AttackTriggers { get; } = [];
        public List<bool> AttackerAnimations { get; } = [];
        public List<bool> ReplayHitCallbacks { get; } = [];

        public ReplayProbe(Creature owner)
        {
            _owner = owner;
            _active = this;
            _harmony.Patch(AccessTools.Method(typeof(Hook), nameof(Hook.BeforeCardPlayed), [typeof(CombatState), typeof(CardPlay)]),
                postfix: new HarmonyMethod(typeof(ReplayProbe), nameof(AfterBeforeCardPlayed)));
            _harmony.Patch(AccessTools.Method(typeof(CreatureCmd), nameof(CreatureCmd.TriggerAnim),
                [typeof(Creature), typeof(string), typeof(float)]),
                prefix: new HarmonyMethod(typeof(ReplayProbe), nameof(CountTrigger)) { priority = Priority.First });
            _harmony.Patch(AccessTools.Method(typeof(AttackCommand), nameof(AttackCommand.Execute)),
                prefix: new HarmonyMethod(typeof(ReplayProbe), nameof(BeforeAttack)) { priority = Priority.Last });
        }

        private static void AfterBeforeCardPlayed(CardPlay cardPlay, ref Task __result)
        {
            if (_active is { } probe && cardPlay.Card.Owner?.Creature == probe._owner)
                __result = probe.ObserveAsync(__result, cardPlay);
        }

        private async Task ObserveAsync(Task original, CardPlay play)
        {
            await original;
            await Task.Yield(); // Also verify the replay scope survives an async continuation.
            bool skip = MeiLinReplayVisuals.ShouldSkip(_owner);
            Plays.Add((play.Card, skip));
            if (!skip)
                return;
            Assert.False(MeiLinAudioService.TryPlayAttackVoice(_owner.Player));
            Task Hit(bool cinematic)
            {
                ReplayHitCallbacks.Add(cinematic);
                return Task.CompletedTask;
            }
            await MeiLinUgPresentation.PlayAsync(_owner, [], Hit);
            await MeiLinUxPresentation.PlayAsync(_owner, [], Hit);
        }

        private static void CountTrigger(Creature creature, string triggerName)
        {
            if (_active is { } probe && creature == probe._owner && triggerName == "Attack")
                probe.AttackTriggers.Add(CznAttackContext.CurrentCardAttackFor(creature));
        }

        private static void BeforeAttack(AttackCommand __instance)
        {
            if (_active is { } probe && __instance.CardPlay?.Card.Owner?.Creature == probe._owner)
                probe.AttackerAnimations.Add((bool)AccessTools.Field(typeof(AttackCommand), "_shouldPlayAnimation").GetValue(__instance)!);
        }

        public void Dispose()
        {
            _harmony.UnpatchAll(_harmony.Id);
            _active = null;
        }
    }
}
