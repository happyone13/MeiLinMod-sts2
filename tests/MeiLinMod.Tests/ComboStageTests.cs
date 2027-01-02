using cznlib.Runtime;
using Godot;
using HarmonyLib;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.Models.Monsters;
using MegaCrit.Sts2.Core.Nodes.Combat;
using MegaCrit.Sts2.Core.Nodes.Rooms;
using MegaCrit.Sts2.Core.Saves;
using MegaCrit.Sts2.Core.Settings;
using TestTheSpire;
using Xunit;
using MegaCrit.Sts2.Core.Commands;
using MeiLinMod.MeiLinModCode.Cards;
using MeiLinMod.MeiLinModCode.Mechanics.Settings;
using MeiLinMod.MeiLinModCode.Vfx;
using Character = MeiLinMod.MeiLinModCode.Character.MeiLinMod;

namespace MeiLinMod.Tests;

// TestMode omits the combat scene. Supply its containers, but use the shipped NCreature
// scenes, Spine models and live combat entities throughout.
public sealed class ComboStageTests : CombatTestSuite
{
    private static NCombatRoom? _room;
    protected override void ConfigureBattle(CombatTestBattleBuilder battle) => battle
        .Player<Character>().AddEnemy<BigDummy>().AddEnemy<BigDummy>().WithSeed("combo-stage");

    private static bool RoomInstance(ref NCombatRoom? __result)
    {
        __result = _room;
        return _room == null;
    }

    private static bool SkipFixture(NCombatRoom __instance) => __instance != _room;

    // Cmd.CustomScaledWait returns synchronously in NonInteractiveMode. Drive the authored
    // delays from the scene clock so the production return waiter can observe a successor.
    private static bool WaitOnSceneClock(float fastSeconds, float standardSeconds,
        CancellationToken cancellationToken, ref Task __result)
    {
        var speed = SaveManager.Instance.PrefsSave.FastMode;
        if (speed == FastModeType.Instant || _room == null) return true;
        var seconds = speed == FastModeType.Fast ? fastSeconds : standardSeconds;
        __result = Delay(seconds).WaitAsync(cancellationToken);
        return false;

        static async Task Delay(float seconds)
        {
            var tree = (SceneTree)Engine.GetMainLoop();
            await tree.ToSignal(tree.CreateTimer(seconds, processAlways: false), SceneTreeTimer.SignalName.Timeout);
        }
    }

    [Theory]
    [InlineData("Normal")]
    [InlineData("Fast")]
    [InlineData("Instant")]
    public async Task Replayed_strike_chains_into_five_swings_on_a_different_target(string mode)
    {
        await Play(await AddToHand<DefendMeilin>());
        var strike = await AddToHand<StrikeMeilin>();
        strike.BaseReplayCount = 1;
        var chain = await AddToHand<ShanDianWuLianBian>();
        await PlayerCmd.SetEnergy(4m, Player);
        var tree = (SceneTree)Engine.GetMainLoop();
        var prefs = SaveManager.Instance.PrefsSave;
        var speed = prefs.FastMode;
        bool effects = MeiLinSharedSettings.CombatEffectsEnabled;
        float volume = MeiLinSharedSettings.VoiceVolume;
        var harmony = new Harmony("MeiLinMod.Tests.ComboStage");
        var room = _room = new NCombatRoom { Size = tree.Root.GetVisibleRect().Size };
        try
        {
            foreach (var method in new[] { "_EnterTree", "_Ready", "_ExitTree" })
                harmony.Patch(AccessTools.Method(typeof(NCombatRoom), method),
                    prefix: new HarmonyMethod(typeof(ComboStageTests), nameof(SkipFixture)));
            var scene = new Control { Name = "SceneContainer" };
            var back = new Control { Name = "BackCombatVfxContainer" };
            var layer = new Control { Name = "CombatVfxContainer" };
            var ui = new NCombatUi();
            room.AddChild(back);
            room.AddChild(scene);
            room.AddChild(layer);
            AccessTools.Property(typeof(NCombatRoom), "Ui").SetValue(room, ui);
            AccessTools.Property(typeof(NCombatRoom), "BackCombatVfxContainer").SetValue(room, back);
            AccessTools.Property(typeof(NCombatRoom), "SceneContainer").SetValue(room, scene);
            AccessTools.Property(typeof(NCombatRoom), "CombatVfxContainer").SetValue(room, layer);
            tree.Root.AddChild(room);
            prefs.FastMode = Enum.Parse<FastModeType>(mode);
            MeiLinSharedSettings.SetCombatEffectsEnabled(true, persist: false);
            MeiLinSharedSettings.SetVoiceVolume(0, persist: false);
            var actor = CreateCreature(Player.Creature, 230);
            CreateCreature(EnemyAt(0), 810);
            CreateCreature(EnemyAt(1), 1370);
            harmony.Patch(AccessTools.PropertyGetter(typeof(NCombatRoom), "Instance"),
                prefix: new HarmonyMethod(typeof(ComboStageTests), nameof(RoomInstance)));
            harmony.Patch(AccessTools.Method(typeof(Cmd), nameof(Cmd.CustomScaledWait)),
                prefix: new HarmonyMethod(typeof(ComboStageTests), nameof(WaitOnSceneClock)));
            Assert.Same(room, NCombatRoom.Instance);
            Assert.Same(actor, room.GetCreatureNode(Player.Creature));
            Assert.True(actor.HasSpineAnimation);
            // Direct attack tracks can still play when another skin replaces the idle state machine.
            actor.SetAnimationTrigger("Idle");
            await tree.ToSignal(tree, SceneTree.SignalName.ProcessFrame);
            await tree.ToSignal(tree, SceneTree.SignalName.ProcessFrame);
            Assert.Equal("idle", actor.SpineAnimation.GetCurrentAnimationName());
            var model = (Node2D)AccessTools.Method(typeof(MeiLinAttackMovementController), "GetModelRoot")
                .Invoke(null, [actor])!;
            var home = model.GlobalPosition;
            int layerIndex = model.ZIndex;
            var first = EnemyAt(0);
            var second = EnemyAt(1);
            int hp1 = first.CurrentHp, hp2 = second.CurrentHp;
            var clips = new List<string>();
            var frames = new CznBenchmarkRecorder { Enabled = true };
            ulong last = Time.GetTicksUsec();
            void Sample()
            {
                ulong now = Time.GetTicksUsec();
                frames.RecordComboFrame((now - last) / 1000.0);
                last = now;
                var clip = actor.SpineAnimation.GetCurrentAnimationName();
                if (clip != null && clips.LastOrDefault() != clip) clips.Add(clip);
            }
            tree.ProcessFrame += Sample;
            try
            {
                await Play(strike, first);
                var firstPos = model.GlobalPosition;
                await Play(chain, second);
                var lastPos = model.GlobalPosition;
                Assert.True(first.CurrentHp < hp1 && second.CurrentHp < hp2);
                if (prefs.FastMode == FastModeType.Instant)
                {
                    Assert.True(firstPos.IsEqualApprox(home) && lastPos.IsEqualApprox(home));
                    Assert.DoesNotContain("attack_play1", clips);
                    return;
                }
                var snapshot = frames.Snapshot();
                GD.Print(FormattableString.Invariant($"[ComboStage] {mode} poses={home}/{firstPos}/{lastPos} clips={string.Join(',', clips)} frames={snapshot.ComboFrames} p99_ms={snapshot.ComboP99Ms:F2}"));
                Assert.True(firstPos.X > home.X + 150 && lastPos.X > firstPos.X + 150);
                string[] expected = ["attack_play1", "attack_play2", "attack_play1", "attack_play2",
                    "attack_play1", "attack_play2", "u2_attack_play"];
                Assert.Equal(expected, clips.SkipWhile(clip => clip != "attack_play1").ToArray());
                var deadline = Time.GetTicksMsec() + 3000;
                while (!model.GlobalPosition.IsEqualApprox(home) && Time.GetTicksMsec() < deadline)
                    await tree.ToSignal(tree, SceneTree.SignalName.ProcessFrame);
                Assert.True(model.GlobalPosition.IsEqualApprox(home));
                Assert.Equal(layerIndex, model.ZIndex);
                Assert.False(MeiLinAttackMovementController.IsPositionedForChain(Player.Creature));
            }
            finally
            {
                tree.ProcessFrame -= Sample;
                MeiLinAttackMovementController.ReturnImmediatelyForNonAttack(Player.Creature);
            }

            NCreature CreateCreature(Creature entity, float x)
            {
                var node = GD.Load<PackedScene>("res://scenes/combat/creature.tscn").Instantiate<NCreature>();
                // Creature.CreateVisuals returns null in TestMode. Use the same model factories directly.
                var visuals = entity.Player?.Character.CreateVisuals() ?? entity.Monster!.CreateVisuals();
                AccessTools.Property(typeof(NCreature), "Entity").SetValue(node, entity);
                AccessTools.Property(typeof(NCreature), "Visuals").SetValue(node, visuals);
                scene.AddChild(node);
                node.Hitbox.MouseFilter = Control.MouseFilterEnum.Ignore;
                node.Position = new Vector2(x, 650);
                ((List<NCreature>)AccessTools.Field(typeof(NCombatRoom), "_creatureNodes").GetValue(room)!).Add(node);
                return node;
            }
        }
        finally
        {
            prefs.FastMode = speed;
            MeiLinSharedSettings.SetVoiceVolume(volume, persist: false);
            MeiLinSharedSettings.SetCombatEffectsEnabled(effects, persist: false);
            // State displays entered before the synthetic room became Instance. Exit symmetrically.
            harmony.Unpatch(AccessTools.PropertyGetter(typeof(NCombatRoom), "Instance"), HarmonyPatchType.Prefix, harmony.Id);
            room.Ui?.Free();
            room.Free();
            _room = null;
            harmony.UnpatchAll(harmony.Id);
            // CreateVisuals schedules run scenes even for Instant. Leave no worker from
            // this fixture for the next battle to collect after the run has changed.
            var deadline = Time.GetTicksMsec() + 15000;
            while (!cznlib.Warmup.CznScenePrewarmer.IsIdle && Time.GetTicksMsec() < deadline)
                await tree.ToSignal(tree, SceneTree.SignalName.ProcessFrame);
            Assert.True(cznlib.Warmup.CznScenePrewarmer.IsIdle);
        }
    }
}
