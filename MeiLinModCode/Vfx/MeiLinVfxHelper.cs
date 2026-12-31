using Godot;
using MegaCrit.Sts2.Core.Bindings.MegaSpine;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.Nodes.Combat;
using MegaCrit.Sts2.Core.Nodes.Rooms;

namespace MeiLinMod.MeiLinModCode.Vfx;

public static class MeiLinVfxHelper
{
    private static readonly StringName DelayMeta = new("meilin_vfx_delay_sec");
    private static readonly StringName PreviewAnimationProperty = new("preview_animation");
    private static readonly StringName SpineSpriteClass = new("SpineSprite");
    private const string DefaultAnimation = "animation";
    private static readonly object SceneCacheLock = new();
    private static readonly Dictionary<string, PackedScene?> SceneCache = new(StringComparer.Ordinal);

    internal static void SeedScene(string scenePath, PackedScene? scene)
    {
        if (string.IsNullOrWhiteSpace(scenePath) || scene == null)
            return;

        lock (SceneCacheLock)
        {
            SceneCache[scenePath] = scene;
        }
    }

    internal static bool IsSceneCached(string scenePath)
    {
        if (string.IsNullOrWhiteSpace(scenePath))
            return false;

        lock (SceneCacheLock)
        {
            return SceneCache.TryGetValue(scenePath, out var cached) && cached != null;
        }
    }

    public static MeiLinVfxPrewarmReport Prewarm(IEnumerable<string> scenePaths)
    {
        string[] paths = scenePaths
            .Where(path => !string.IsNullOrWhiteSpace(path))
            .Distinct(StringComparer.Ordinal)
            .ToArray();
        int loaded = 0;
        foreach (string scenePath in paths)
        {
            if (GetOrLoadScene(scenePath) != null)
                loaded++;
        }

        return new MeiLinVfxPrewarmReport(paths.Length, loaded);
    }

    public static Node2D? PlayAtCreature(
        string scenePath,
        Creature? creature,
        Vector2 offset = default,
        float uniformScale = 1f,
        string animationName = DefaultAnimation,
        int? zIndex = null,
        bool followCreature = false)
    {
        if (creature == null)
            return null;

        var room = NCombatRoom.Instance;
        var creatureNode = room?.GetCreatureNode(creature);
        if (room == null || creatureNode == null || !GodotObject.IsInstanceValid(creatureNode))
            return null;

        var instance = PlayComposite(
            scenePath,
            room.CombatVfxContainer,
            creatureNode.VfxSpawnPosition + offset,
            animationName,
            uniformScale,
            zIndex);

        if (instance != null && followCreature)
            instance.AddChild(new MeiLinFollowCreatureVfx { Target = creatureNode, Offset = offset });

        return instance;
    }

    public static Node2D? PlayComposite(
        string scenePath,
        Node parent,
        Vector2 globalPosition,
        string animationName = DefaultAnimation,
        float uniformScale = 1f,
        int? zIndex = null) =>
        PlayCompositeInternal(scenePath, parent, parent, globalPosition, animationName, uniformScale, zIndex);

    internal static Node2D? PlayCommandComposite(
        string scenePath, Node2D commandRoot, Vector2 globalPosition, float uniformScale, int? zIndex)
    {
        if (!GodotObject.IsInstanceValid(commandRoot) || commandRoot.IsQueuedForDeletion() ||
            !commandRoot.IsInsideTree() || commandRoot.GetParent() is not { } roomContainer)
            return null;
        return PlayCompositeInternal(scenePath, commandRoot, roomContainer, globalPosition,
            DefaultAnimation, uniformScale, zIndex);
    }

    private static Node2D? PlayCompositeInternal(
        string scenePath, Node parent, Node home, Vector2 globalPosition, string animationName,
        float uniformScale, int? zIndex)
    {
        if (!GodotObject.IsInstanceValid(parent) || parent.IsQueuedForDeletion() ||
            !GodotObject.IsInstanceValid(home) || home.IsQueuedForDeletion())
            return null;

        var scene = GetOrLoadScene(scenePath);
        if (scene == null)
            return null;

        Node2D root;
        try
        {
            root = OneShotVfxPool.RentForPlayback(home, parent, scenePath + "|" + animationName, scene).Root;
            root.GlobalPosition = globalPosition;
            root.Scale *= new Vector2(uniformScale, uniformScale);
            if (zIndex.HasValue)
                root.ZIndex = zIndex.Value;
        }
        catch (Exception ex)
        {
            MainFile.Logger.Info($"[MeiLinVfx] Instantiate failed. scene={scenePath}, ex={ex.GetType().Name}: {ex.Message}");
            return null;
        }

        PlaySpinesAndAutoFree(root, animationName);
        return root;
    }

    private static PackedScene? GetOrLoadScene(string scenePath)
    {
        lock (SceneCacheLock)
        {
            if (SceneCache.TryGetValue(scenePath, out var cachedScene))
                return cachedScene;
        }

        if (MeiLinBudgetedScenePrewarmer.TryTakeLoadedImmediate(scenePath, out var threadedScene) && threadedScene != null)
        {
            lock (SceneCacheLock)
            {
                SceneCache[scenePath] = threadedScene;
            }

            return threadedScene;
        }

        PackedScene? scene;
        try
        {
            scene = ResourceLoader.Load<PackedScene>(scenePath, "", ResourceLoader.CacheMode.Reuse);
        }
        catch (Exception ex)
        {
            MainFile.Logger.Info($"[MeiLinVfx] Load failed. scene={scenePath}, ex={ex.GetType().Name}: {ex.Message}");
            return null;
        }

        if (scene == null)
        {
            MainFile.Logger.Info($"[MeiLinVfx] Scene missing: {scenePath}");
            return null;
        }

        lock (SceneCacheLock)
        {
            SceneCache[scenePath] = scene;
        }

        return scene;
    }

    public static void TriggerParticles(Node root)
    {
        var nodes = CollectNodes(root);
        for (int i = 0; i < nodes.Count; i++)
        {
            var node = nodes[i];
            if (node is not GpuParticles2D particles)
                continue;

            try
            {
                particles.Restart();
                particles.Emitting = true;
            }
            catch (Exception ex)
            {
                MainFile.Logger.Info($"[MeiLinVfx] Particle trigger failed. node={node.Name}, ex={ex.GetType().Name}: {ex.Message}");
            }
        }
    }

    public static void PlaySpinesAndAutoFree(Node2D root, string animationName)
    {
        if (!GodotObject.IsInstanceValid(root))
            return;

        var lease = OneShotVfxPool.Find(root);
        int generation = lease?.Generation ?? 0;
        bool IsCurrent() => lease?.IsCurrent(generation) ?? GodotObject.IsInstanceValid(root);
        var nodes = lease?.Nodes ?? CollectNodes(root);
        HideDelayedNodes(nodes);

        var sprites = new List<(Node Node, MegaSprite Sprite, string AnimationName, float Delay)>();
        var spineNodes = lease?.Spines;
        if (spineNodes == null)
        {
            spineNodes = new List<(Node Node, MegaSprite Sprite)>();
            for (int i = 0; i < nodes.Count; i++)
            {
                var node = nodes[i];
                if (node.IsClass(SpineSpriteClass))
                    spineNodes.Add((node, new MegaSprite(node)));
            }
        }
        foreach (var (node, sprite) in spineNodes)
        {
            try
            {
                var resolvedAnimationName = ResolveAnimationName(node, sprite, animationName);
                if (resolvedAnimationName != null)
                    sprites.Add((node, sprite, resolvedAnimationName, GetEffectiveDelay(node)));
            }
            catch
            {
                // Node is not compatible with MegaSprite.
            }
        }

        foreach (var node in nodes)
        {
            if (node is not GpuParticles2D particles)
                continue;

            var delay = GetEffectiveDelay(node);
            StartAfter(root, delay, () =>
            {
                if (!IsCurrent())
                    return;
                ShowDelayedAncestors(node);
                TriggerParticle(particles);
            });
        }

        var particleDuration = EstimateParticleDuration(nodes);
        var pendingConditions = 0;
        var freed = false;

        void CompleteCondition()
        {
            if (freed || !IsCurrent())
                return;

            pendingConditions--;
            if (pendingConditions > 0)
                return;

            freed = true;
            if (lease != null)
                lease.Return(generation);
            else
                QueueFree(root);
        }

        // Set the full count before starting animations: a completion can fire synchronously.
        pendingConditions = (sprites.Count > 0 ? 1 : 0) + (particleDuration > 0f ? 1 : 0);
        if (sprites.Count > 0)
        {
            var remainingSprites = sprites.Count;

            foreach (var pair in sprites)
            {
                var sprite = pair.Sprite;
                var node = pair.Node;

                bool completed = false;
                void CompleteSprite()
                {
                    if (completed || freed || !IsCurrent())
                        return;
                    completed = true;
                    remainingSprites--;
                    if (remainingSprites > 0)
                        return;

                    CompleteCondition();
                }
                StartAfter(root, pair.Delay, () =>
                {
                    if (!IsCurrent())
                        return;
                    ShowDelayedAncestors(node);
                    try
                    {
                        var callback = Callable.From<GodotObject, GodotObject, GodotObject>((_, _, _) => CompleteSprite());
                        if (lease != null)
                            lease.Connect(sprite, callback);
                        else
                            sprite.ConnectAnimationCompleted(callback);
                        sprite.GetAnimationState().SetAnimation(pair.AnimationName, loop: false);
                    }
                    catch (Exception ex)
                    {
                        MainFile.Logger.Info($"[MeiLinVfx] Spine play failed. anim={pair.AnimationName}, ex={ex.GetType().Name}: {ex.Message}");
                        CompleteSprite();
                    }
                });
            }
        }

        if (particleDuration > 0f)
        {
            AutoCompleteAfter(root, MathF.Max(0.1f, particleDuration), CompleteCondition);
        }

        if (pendingConditions == 0)
        {
            freed = true;
            if (lease != null)
                lease.Return(generation);
            else
                QueueFree(root);
        }
    }

    private static List<Node> CollectNodes(Node root)
    {
        var result = new List<Node>(8);
        var stack = new Stack<Node>(8);
        stack.Push(root);
        while (stack.Count > 0)
        {
            var current = stack.Pop();
            result.Add(current);
            int childCount = current.GetChildCount();
            for (int i = childCount - 1; i >= 0; i--)
                stack.Push(current.GetChild(i));
        }

        return result;
    }

    private static float EstimateParticleDuration(List<Node> nodes)
    {
        bool hasParticles = false;
        var max = 0f;
        for (int i = 0; i < nodes.Count; i++)
        {
            var node = nodes[i];
            if (node is not GpuParticles2D particles)
                continue;

            hasParticles = true;
            var speed = MathF.Max(0.01f, (float)particles.SpeedScale);
            var delay = GetEffectiveDelay(node);
            var duration = delay + ((float)particles.Lifetime + (float)particles.Preprocess) / speed;
            max = MathF.Max(max, duration);
        }

        return hasParticles ? max + 0.15f : 0f;
    }

    private static string? ResolveAnimationName(Node node, MegaSprite sprite, string fallbackAnimationName)
    {
        var previewAnimation = "";
        try
        {
            previewAnimation = node.Get(PreviewAnimationProperty).AsString();
        }
        catch
        {
        }

        if (!string.IsNullOrWhiteSpace(previewAnimation) && sprite.HasAnimation(previewAnimation))
            return previewAnimation;

        if (!string.IsNullOrWhiteSpace(fallbackAnimationName) && sprite.HasAnimation(fallbackAnimationName))
            return fallbackAnimationName;

        return null;
    }

    private static void HideDelayedNodes(List<Node> nodes)
    {
        foreach (var node in nodes)
        {
            if (GetOwnDelay(node) <= 0f)
                continue;

            if (node is CanvasItem canvasItem)
                canvasItem.Visible = false;
        }
    }

    private static void ShowDelayedAncestors(Node node)
    {
        Node? current = node;
        while (current != null)
        {
            if (GetOwnDelay(current) > 0f && current is CanvasItem canvasItem)
                canvasItem.Visible = true;

            current = current.GetParent();
        }
    }

    private static float GetEffectiveDelay(Node node)
    {
        var delay = 0f;
        Node? current = node;
        while (current != null)
        {
            delay += GetOwnDelay(current);
            current = current.GetParent();
        }

        return delay;
    }

    private static float GetOwnDelay(Node node)
    {
        if (!GodotObject.IsInstanceValid(node) || !node.HasMeta(DelayMeta))
            return 0f;

        try
        {
            return MathF.Max(0f, node.GetMeta(DelayMeta).AsSingle());
        }
        catch
        {
            return 0f;
        }
    }

    private static async void StartAfter(Node node, float seconds, Action action)
    {
        if (!GodotObject.IsInstanceValid(node))
            return;

        try
        {
            var tree = node.GetTree();
            if (tree != null && seconds > 0f)
            {
                var timer = tree.CreateTimer(seconds);
                await node.ToSignal(timer, SceneTreeTimer.SignalName.Timeout);
            }
        }
        catch
        {
        }

        if (GodotObject.IsInstanceValid(node))
            action();
    }

    private static void TriggerParticle(GpuParticles2D particles)
    {
        try
        {
            particles.Restart();
            particles.Emitting = true;
        }
        catch (Exception ex)
        {
            MainFile.Logger.Info($"[MeiLinVfx] Particle trigger failed. node={particles.Name}, ex={ex.GetType().Name}: {ex.Message}");
        }
    }

    private static async void AutoCompleteAfter(Node node, float seconds, Action action)
    {
        if (!GodotObject.IsInstanceValid(node))
            return;

        try
        {
            var tree = node.GetTree();
            if (tree != null && seconds > 0f)
            {
                var timer = tree.CreateTimer(seconds);
                await node.ToSignal(timer, SceneTreeTimer.SignalName.Timeout);
            }
        }
        catch
        {
        }

        if (GodotObject.IsInstanceValid(node))
            action();
    }

    private static void QueueFree(Node node)
    {
        if (GodotObject.IsInstanceValid(node))
            node.QueueFree();
    }
}

public partial class MeiLinFollowCreatureVfx : Node
{
    [Export] public NCreature? Target;
    [Export] public Vector2 AnchorOffset;
    [Export] public Vector2 Offset;

    public override void _Process(double delta)
    {
        if (Target == null || !GodotObject.IsInstanceValid(Target))
            return;

        if (GetParent() is Node2D parent)
            parent.GlobalPosition = Target.VfxSpawnPosition + AnchorOffset + Offset;
    }
}
