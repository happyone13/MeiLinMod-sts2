using cznlib.Cards;
using MegaCrit.Sts2.Core.Models;
using Godot;
using MegaCrit.Sts2.Core.Commands;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Models.Cards;
using MegaCrit.Sts2.Core.Models.Monsters;
using MegaCrit.Sts2.Core.Nodes.Cards;
using MeiLinMod.MeiLinModCode.Cards;
using MeiLinMod.MeiLinModCode.Mechanics.Settings;
using TestTheSpire;
using Xunit;
using Character = MeiLinMod.MeiLinModCode.Character.MeiLinMod;

namespace MeiLinMod.Tests;

public sealed class CardVisualOwnershipTests : CombatTestSuite
{
    private const string FacePath = "%CardContainer/" + CznCardSkinFace.FaceNodeName;

    protected override void ConfigureBattle(CombatTestBattleBuilder battle) =>
        battle.Player<Character>().AddEnemy<BigDummy>().WithSeed("meilin-card-ownership");

    [Fact]
    public async Task Combat_feedback_matches_only_the_meilin_battle_scene()
    {
        await Play(await AddToHand<DefendMeilin>());
        Assert.True(cznlib.Presentation.CznCharacterPatches.IsActive("MeiLinMod/meilin", Player.Character),
            $"{Player.Character.Id.Entry} {((Character)Player.Character).CustomVisualsPath}");
        Assert.False(cznlib.Presentation.CznCharacterPatches.IsActive("YukiMod/yuki", Player.Character));
        Assert.True(Player.Creature.Block > 0);
    }

    [Fact]
    public async Task All_registered_models_have_card_local_art_and_known_dynamic_scenes()
    {
        await Play(await AddToHand<DefendMeilin>());
        var types = typeof(DefendMeilin).Assembly.GetTypes().Where(t => !t.IsAbstract && (typeof(MeiLinModCard).IsAssignableFrom(t))).ToArray();
        Assert.Equal(115, types.Length);
        var live = new List<string>();
        foreach (var type in types)
        {
            string key = ModelDb.GetId(type).Entry;
            var choice = Assert.Single(CznCardSkinRegistry.GetChoices(key), c => c.SkinId == "MeiLinMod:base");
            var spec = Assert.IsType<CznCardSkinSpec>(choice.Spec);
            Assert.True(ResourceLoader.Exists(spec.StaticTexturePath!), key);
            Assert.Equal(type == typeof(GloomyEscape), spec.StaticTexturePath!.EndsWith("/card.png"));
            if (spec.SpineScenePath == null) continue;
            Assert.True(ResourceLoader.Exists(spec.SpineScenePath), key);
            live.Add(type.Name);
        }
        Assert.Equal(new[] { "AttackDefenseUnity", "FireDragonGem", "HuoLongJingTian", "ShengLongJiao", "XiangzuSpiritCard" }, live.OrderBy(name => name, StringComparer.Ordinal));
    }

    [Fact]
    public async Task Shared_face_reuses_controls_updates_cost_and_returns_vanilla_card_cleanly()
    {
        await Play(await AddToHand<DefendMeilin>());
        var owned = await AddToHand<DefendMeilin>();
        var vanilla = await AddToHand<StrikeIronclad>();
        var card = CreateCard();
        var reference = CreateCard();
        try
        {
            reference.Model = vanilla;
            Refresh(reference);
            card.Model = owned;
            Refresh(card);
            var face = card.GetNode<CznCardSkinFace>(FacePath);
            Assert.True(face.Visible);
            var cost = face.GetNode<Label>("Header/EnergyGroup/EnergyLabel");
            var description = face.GetNode<RichTextLabel>("DescriptionLabel");
            card.UpdateVisuals(PileType.None, CardPreviewMode.Normal);
            Assert.Contains("5", description.GetParsedText());
            owned.UpgradeInternal();
            card.UpdateVisuals(PileType.None, CardPreviewMode.Upgrade);
            Assert.Same(face, card.GetNode<CznCardSkinFace>(FacePath));
            Assert.Contains("8", description.GetParsedText());
            owned.EnergyCost.SetThisTurn(0);
            Refresh(card);
            Assert.Same(face, card.GetNode<CznCardSkinFace>(FacePath));
            Assert.Same(cost, face.GetNode<Label>("Header/EnergyGroup/EnergyLabel"));
            Assert.Equal("0", cost.Text);
            Assert.NotEmpty(face.GetNode<Label>("Header/CategoryRow/CategoryLabel").Text);
            Assert.NotEmpty(face.GetNode<Label>("Header/TitleLabel").Text);
            card.Model = vanilla;
            Refresh(card);
            Assert.Null(card.GetNodeOrNull<Node>(FacePath));
            Assert.Equal(reference.GetNode<TextureRect>("%Portrait").Texture, card.GetNode<TextureRect>("%Portrait").Texture);
            foreach (string path in new[] { "%TitleLabel", "%EnergyIcon", "%TypeLabel", "%Frame" })
            {
                var expected = reference.GetNode<Control>(path);
                var actual = card.GetNode<Control>(path);
                Assert.Equal(expected.Position, actual.Position);
                Assert.Equal(expected.Visible, actual.Visible);
                Assert.Equal(expected.GetIndex(), actual.GetIndex());
            }
        }
        finally
        {
            card.Free();
            reference.Free();
        }
    }

    [Fact]
    public async Task Dynamic_portrait_reuses_one_viewport_and_releases_it_on_toggle_and_pool_return()
    {
        await Play(await AddToHand<DefendMeilin>());
        var owned = await AddToHand<FireDragonGem>();
        var card = CreateCard();
        bool previous = MeiLinSharedSettings.DynamicCardPortraitsEnabled;
        try
        {
            MeiLinSharedSettings.SetDynamicCardPortraitsEnabled(true, persist: false);
            card.Model = owned;
            Refresh(card);
            var face = card.GetNode<CznCardSkinFace>(FacePath);
            var slot = face.GetNode<Control>("LiveArtSlot");
            var art = face.GetNode<TextureRect>("Art");
            var root = Assert.Single(slot.GetChildren());
            Assert.NotNull(root.GetNode<SubViewport>("ViewportContainer/SubViewport"));
            Refresh(card);
            Assert.Same(root, Assert.Single(slot.GetChildren()));
            MeiLinSharedSettings.SetDynamicCardPortraitsEnabled(false, persist: false);
            Assert.Empty(slot.GetChildren());
            Assert.True(art.Visible);
            Assert.NotNull(art.Texture);
            MeiLinSharedSettings.SetDynamicCardPortraitsEnabled(true, persist: false);
            Assert.Single(slot.GetChildren());
            card.OnFreedToPool();
            Assert.Null(card.GetNodeOrNull<Node>(FacePath));
            Assert.Empty(slot.GetChildren());
            Assert.Null(card.GetNode<TextureRect>("%Portrait").Texture);
        }
        finally
        {
            card.Free();
            MeiLinSharedSettings.SetDynamicCardPortraitsEnabled(previous, persist: false);
        }
    }

    private static NCard CreateCard(Node? parent = null)
    {
        var result = ResourceLoader.Load<PackedScene>("res://scenes/cards/card.tscn").Instantiate<NCard>();
        result.Scale = Vector2.One * 1.2f;
        (parent ?? ((SceneTree)Engine.GetMainLoop()).Root).AddChild(result);
        return result;
    }

    private static void Refresh(NCard card) => card.UpdateVisuals(PileType.Hand, CardPreviewMode.Normal);

    [YukiLoadedFact]
    public async Task CoLoaded_dynamic_faces_follow_the_profile_preview_and_pile_of_the_same_card()
    {
        await Play(await AddToHand<DefendMeilin>());
        var gem = await AddToHand<FireDragonGem>();
        var yukiType = YukiAssembly()!.GetType("YukiMod.YukiModCode.Cards.BaDao", throwOnError: true)!;
        var draw = Combat.CreateCard(ModelDb.GetById<CardModel>(ModelDb.GetId(yukiType)), Player);
        await CardPileCmd.AddGeneratedCardToCombat(draw, PileType.Hand, Player, CardPilePosition.Top);
        var registry = typeof(CznCardSkinRegistry);
        var saved = (CznCardSkinPreferences)HarmonyLib.AccessTools.Property(registry, "Preferences").GetValue(null)!;
        var host = registry.Assembly.GetType("cznlib.Cards.CznCardSkinHost", throwOnError: true)!;
        var preview = HarmonyLib.AccessTools.Method(host, "SetPreviewOverride");
        var clear = HarmonyLib.AccessTools.Method(host, "ClearPreviewOverride");
        var card = CreateCard();
        bool dynamic = MeiLinSharedSettings.DynamicCardPortraitsEnabled;
        try
        {
            MeiLinSharedSettings.SetDynamicCardPortraitsEnabled(true, persist: false);
            var original = new CznCardSkinPreferences();
            original.SelectedSkinByCard[gem.Id.Entry] = "MeiLinMod:base";
            original.SelectedSkinByCard[draw.Id.Entry] = "YukiMod:base";
            CznCardSkinRegistry.LoadPreferences(original);
            Assert.True(CznCardSkinRegistry.TryResolve(draw, out var blade));
            Assert.True(CznCardSkinRegistry.TryResolve(gem, out var dragon));
            Assert.NotNull(blade!.SpineScenePath);
            Assert.NotNull(dragon!.SpineScenePath);
            var alternate = dragon with { StaticTexturePath = blade.StaticTexturePath, SpineScenePath = null };
            using var external = CznCardSkinRegistry.RegisterCardSkinOption("test-manager", gem.Id.Entry,
                new CznCardSkinOption("test:alt", "Alternate", alternate));
            foreach (var model in new CardModel[] { gem, draw, gem })
            {
                card.Model = model;
                foreach (var pile in new[] { PileType.Deck, PileType.None, PileType.Hand, PileType.Play,
                             PileType.Hand, PileType.Discard, PileType.Draw, PileType.Exhaust, PileType.Hand })
                {
                    card.UpdateVisuals(pile, CardPreviewMode.Normal);
                    var face = card.GetNode<CznCardSkinFace>(FacePath);
                    bool live = pile is PileType.Hand or PileType.Play or PileType.None;
                    Assert.Equal(live ? 1 : 0, face.GetNode<Control>("LiveArtSlot").GetChildCount());
                    Assert.NotEmpty(face.GetNode<Label>("Header/TitleLabel").Text);
                }
                card.UpdateVisuals(PileType.None, CardPreviewMode.Upgrade);
                Assert.NotNull(card.GetNodeOrNull<CznCardSkinFace>(FacePath));
                Refresh(card);
            }
            var other = new CznCardSkinPreferences();
            other.SelectedSkinByCard[gem.Id.Entry] = "test:alt";
            CznCardSkinRegistry.LoadPreferences(other);
            Refresh(card);
            Assert.Equal(blade.StaticTexturePath, card.GetNode<TextureRect>(FacePath + "/Art").Texture.ResourcePath);
            Assert.Empty(card.GetNode<Control>(FacePath + "/LiveArtSlot").GetChildren());
            preview.Invoke(null, [card, null, true]);
            Assert.True(CznCardSkinRegistry.TryGetPreviewOverride(card, out var vanilla));
            Assert.Null(vanilla);
            Assert.Null(card.GetNodeOrNull<Node>(FacePath));
            CznCardSkinRegistry.LoadPreferences(original);
            Refresh(card);
            Assert.Null(card.GetNodeOrNull<Node>(FacePath));
            clear.Invoke(null, [card]);
            Refresh(card);
            Assert.Equal(dragon.StaticTexturePath, card.GetNode<TextureRect>(FacePath + "/Art").Texture.ResourcePath);
            Assert.Single(card.GetNode<Control>(FacePath + "/LiveArtSlot").GetChildren());
        }
        finally
        {
            CznCardSkinRegistry.LoadPreferences(saved);
            MeiLinSharedSettings.SetDynamicCardPortraitsEnabled(dynamic, persist: false);
            card.Free();
        }
    }

    [YukiLoadedFact]
    public async Task CoLoaded_MeiLin_to_Yuki_to_MeiLin_to_vanilla_relinquishes_the_real_card()
    {
        await Play(await AddToHand<DefendMeilin>());
        var meilin = await AddToHand<DefendMeilin>();
        var vanilla = await AddToHand<StrikeIronclad>();
        var yukiType = YukiAssembly()!.GetType("YukiMod.YukiModCode.Cards.DefendYuki", throwOnError: true)!;
        var yuki = Combat.CreateCard(ModelDb.GetById<CardModel>(ModelDb.GetId(yukiType)), Player);
        await CardPileCmd.AddGeneratedCardToCombat(yuki, PileType.Hand, Player, CardPilePosition.Top);
        SubViewport? viewport = null;
        if (DisplayServer.GetName() != "headless")
        {
            viewport = new SubViewport
            {
                Size = new Vector2I(1280, 720), TransparentBg = true, Disable3D = true,
                RenderTargetUpdateMode = SubViewport.UpdateMode.Always
            };
            ((SceneTree)Engine.GetMainLoop()).Root.AddChild(viewport);
        }
        var card = CreateCard(viewport);
        var reference = CreateCard(viewport);
        try
        {
            reference.Model = vanilla;
            Refresh(reference);
            var marker = new Control { Name = "UnrelatedSkinMarker", Modulate = Colors.Teal, Visible = false };
            card.Body.AddChild(marker);
            void TakeOver(CardModel model)
            {
                card.Model = model;
                Refresh(card);
                var face = card.GetNode<CznCardSkinFace>(FacePath);
                Assert.True(CznCardSkinRegistry.TryResolveForCard(card, out var spec));
                Assert.Equal(spec!.StaticTexturePath, face.GetNode<TextureRect>("Art").Texture.ResourcePath);
                Refresh(card);
                Assert.Same(face, card.GetNode<CznCardSkinFace>(FacePath));
                Assert.Equal(Colors.Teal, marker.Modulate);
                Assert.False(marker.Visible);
            }

            TakeOver(meilin);
            TakeOver(yuki);
            TakeOver(meilin);
            card.Model = vanilla;
            Refresh(card);
            Assert.Null(card.GetNodeOrNull<Node>(FacePath));
            foreach (string path in new[] { "%Portrait", "%AncientPortrait", "%EnergyIcon", "%Frame" })
            {
                var actual = card.GetNode<TextureRect>(path);
                var expected = reference.GetNode<TextureRect>(path);
                Assert.Equal(expected.Texture, actual.Texture);
                Assert.Equal(expected.Visible, actual.Visible);
                Assert.Equal(expected.Position, actual.Position);
            }
            Assert.Same(card.Body, marker.GetParent());
            Assert.Equal(Colors.Teal, marker.Modulate);
            Assert.False(marker.Visible);
            if (viewport != null)
                await CompareVanillaRendering(viewport, card, reference);
        }
        finally
        {
            card.Free();
            reference.Free();
            viewport?.Free();
        }
    }

    private static async Task CompareVanillaRendering(SubViewport viewport, NCard reused, NCard reference,
        [System.Runtime.CompilerServices.CallerFilePath] string sourcePath = "")
    {
        int tile = viewport.Size.X / 2;
        var center = new Vector2(tile / 2, viewport.Size.Y / 2);
        reused.GlobalPosition += center - reused.GetNode<Control>("%Frame").GetGlobalRect().GetCenter();
        reference.GlobalPosition += center + Vector2.Right * tile - reference.GetNode<Control>("%Frame").GetGlobalRect().GetCenter();
        var tree = (SceneTree)Engine.GetMainLoop();
        await tree.ToSignal(tree, SceneTree.SignalName.ProcessFrame);
        await tree.ToSignal(RenderingServer.Singleton, RenderingServer.SignalName.FramePostDraw);
        using var image = viewport.GetTexture().GetImage();
        var output = Path.GetFullPath(Path.Combine(Path.GetDirectoryName(sourcePath)!, "..", "..", "tmp", "card-frame-coload-vanilla.png"));
        Directory.CreateDirectory(Path.GetDirectoryName(output)!);
        Assert.Equal(Error.Ok, image.SavePng(output));
        int drawn = 0, different = 0;
        var colors = new HashSet<Color>();
        for (int y = 0; y < image.GetHeight(); y += 4)
        for (int x = 0; x < tile; x += 4)
        {
            var a = image.GetPixel(x, y);
            var b = image.GetPixel(x + tile, y);
            if (Math.Max(a.A, b.A) < 0.08f) continue;
            drawn++;
            colors.Add(b);
            if (Math.Abs(a.R - b.R) > 0.05f || Math.Abs(a.G - b.G) > 0.05f ||
                Math.Abs(a.B - b.B) > 0.05f || Math.Abs(a.A - b.A) > 0.05f)
                different++;
        }
        Assert.True(drawn > 1000 && colors.Count > 32, "The reference card must render as a nonblank image.");
        Assert.True(different <= drawn * 0.01, $"Reused (left) and fresh (right) Strike differ at {different}/{drawn} drawn sample points: {output}");
    }

    private static System.Reflection.Assembly? YukiAssembly() =>
        AppDomain.CurrentDomain.GetAssemblies().FirstOrDefault(assembly => assembly.GetName().Name == "YukiMod");

    private sealed class YukiLoadedFactAttribute : FactAttribute
    {
        public YukiLoadedFactAttribute()
        {
            if (YukiAssembly() == null)
                Skip = "Requires MeiLinMod and YukiMod loaded in the same game process.";
        }
    }
}
