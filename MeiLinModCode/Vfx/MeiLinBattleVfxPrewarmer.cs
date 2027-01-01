using cznlib.Runtime;
using cznlib.Warmup;
using System.Diagnostics;
using Godot;
using MegaCrit.Sts2.Core.Nodes.Rooms;
using MeiLinMod.MeiLinModCode.Config;
using MeiLinCharacter = MeiLinMod.MeiLinModCode.Character.MeiLinMod;

namespace MeiLinMod.MeiLinModCode.Vfx;

public static class MeiLinBattleVfxPrewarmer
{
    private const float WarmAlpha = 0.001f;
    private const double SlowFrameThresholdMs = 33.3;
    private static readonly double TicksToMs = 1000.0 / Stopwatch.Frequency;
    private static int _generation;

    public static void Start(NCombatRoom room)
    {
        int generation = Interlocked.Increment(ref _generation);
        if (!MeiLinModConfig.UseCombatEffects || room == null || !GodotObject.IsInstanceValid(room))
            return;
        RunAsync(room, generation);
    }

    private static async void RunAsync(NCombatRoom room, int generation)
    {
        int warmed = 0;
        int failed = 0;
        try
        {
            await NextFrame(room);
            if (!IsCurrent(room, generation))
                return;
            await NextFrame(room);
            if (!IsCurrent(room, generation) ||
                !room.CreatureNodes.Any(node => node.Entity?.Player?.Character is MeiLinCharacter))
                return;

            MeiLinUxPresentation.PrefetchOpening(room);
            string[] scenePaths = MeiLinCommandVfxCoordinator.GetBattleWarmScenePaths()
                .Concat(MeiLinAttackMovementController.GetPreloadScenePaths())
                .Where(path => !string.IsNullOrWhiteSpace(path))
                .Distinct(StringComparer.Ordinal)
                .ToArray();

            foreach (string scenePath in scenePaths)
            {
                if (!IsCurrent(room, generation))
                    return;

                int waitFrames = 0;
                while (!MeiLinVfxHelper.IsSceneCached(scenePath) &&
                       !CznScenePrewarmer.IsCompletedOrFailed(scenePath) &&
                       waitFrames < 20)
                {
                    await NextFrame(room);
                    if (!IsCurrent(room, generation))
                        return;
                    waitFrames++;
                }

                await WaitForIdleFrame(room, generation);
                if (!IsCurrent(room, generation))
                    return;

                // Deep warmup must never switch to blocking playback after the wait budget.
                if (!MeiLinVfxHelper.IsSceneCached(scenePath))
                    continue;

                Node2D? instance = MeiLinVfxHelper.PlayComposite(
                    scenePath,
                    room.CombatVfxContainer,
                    Vector2.Zero);
                if (instance == null)
                {
                    failed++;
                    await NextFrame(room);
                    continue;
                }

                var lease = CznOneShotVfxPool.Find(instance);
                long instanceGeneration = lease?.Generation ?? 0;
                try
                {
                    instance.Modulate = new Color(1f, 1f, 1f, WarmAlpha);
                    warmed++;
                    await NextFrame(room);
                    if (!IsCurrent(room, generation))
                        return;
                    await NextFrame(room);
                    if (!IsCurrent(room, generation))
                        return;
                }
                finally
                {
                    if (lease != null)
                        lease.Return(instanceGeneration);
                    else if (GodotObject.IsInstanceValid(instance))
                        instance.QueueFree();
                }

                await NextFrame(room);
            }

            if (IsCurrent(room, generation))
            {
                MainFile.Logger.Info(
                    $"[MeiLinVfx] Battle deep prewarm complete. warmed={warmed}/{scenePaths.Length}, failed={failed}.");
            }
        }
        catch (Exception ex)
        {
            if (IsCurrent(room, generation))
                MainFile.Logger.Info($"[MeiLinVfx] Battle deep prewarm stopped. ex={ex.GetType().Name}: {ex.Message}");
        }
    }

    private static bool IsCurrent(NCombatRoom room, int generation)
    {
        return cznlib.Warmup.CznWarmup.Enabled && generation == Volatile.Read(ref _generation) &&
               MeiLinModConfig.UseCombatEffects &&
               GodotObject.IsInstanceValid(room) && !room.IsQueuedForDeletion() && room.IsInsideTree() &&
               ReferenceEquals(NCombatRoom.Instance, room) &&
               GodotObject.IsInstanceValid(room.CombatVfxContainer) && !room.CombatVfxContainer.IsQueuedForDeletion();
    }

    private static async Task WaitForIdleFrame(NCombatRoom room, int generation)
    {
        for (int tries = 0; tries < 4; tries++)
        {
            long start = Stopwatch.GetTimestamp();
            await NextFrame(room);
            if (!IsCurrent(room, generation))
                return;
            if ((Stopwatch.GetTimestamp() - start) * TicksToMs <= SlowFrameThresholdMs)
                return;
        }
    }

    private static async Task NextFrame(Node node)
    {
        SceneTree? tree = node.GetTree();
        if (tree != null)
            await node.ToSignal(tree, SceneTree.SignalName.ProcessFrame);
    }
}
