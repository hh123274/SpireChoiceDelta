using HarmonyLib;
using MegaCrit.Sts2.Core.Models.Relics;
using SpireHost.Driver;

namespace SpireChoiceDelta;

// FromDeckForTransformation exposes no requesting model. Observe the task
// already returned by Astrolabe, without invoking a pickup or consuming RNG.
internal static class TransformContext
{
    private static readonly PendingTransformTasks Pending = new();

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(AccessTools.Method(typeof(Astrolabe), nameof(Astrolabe.AfterObtained)),
            postfix: new HarmonyMethod(typeof(TransformContext), nameof(AfterObtained)));
    }

    private static void AfterObtained(Astrolabe __instance, Task __result)
    {
        try
        {
            if (__instance.Owner is {} player && __result is not null)
                Pending.Add(player, __result);
        }
        catch (Exception e) { Entry.Log("Transform context: " + e.Message); }
    }

    internal static bool UpgradesRandomResult(CardSelectContext selection) =>
        selection.Kind == CardSelectKind.DeckTransform && selection.CardToTransformation is null &&
        selection.SourceModel is null or Astrolabe && selection.Player is {} player && Pending.Contains(player);
}

// Reference identity prevents an old run/player from supplying context to a
// later one. A completed, cancelled, or failed task can never remain active.
internal sealed class PendingTransformTasks
{
    private readonly object _gate = new();
    private readonly Dictionary<object, HashSet<Task>> _tasks = new(ReferenceEqualityComparer.Instance);

    internal void Add(object owner, Task task)
    {
        if (task.IsCompleted) return;
        lock (_gate)
        {
            if (!_tasks.TryGetValue(owner, out var pending)) _tasks[owner] = pending = new();
            pending.Add(task);
        }
        _ = task.ContinueWith(completed =>
        {
            lock (_gate)
            {
                if (!_tasks.TryGetValue(owner, out var pending)) return;
                pending.Remove(completed);
                if (pending.Count == 0) _tasks.Remove(owner);
            }
        }, CancellationToken.None, TaskContinuationOptions.ExecuteSynchronously, TaskScheduler.Default);
    }

    internal bool Contains(object owner)
    {
        lock (_gate)
        {
            if (!_tasks.TryGetValue(owner, out var pending)) return false;
            pending.RemoveWhere(task => task.IsCompleted);
            if (pending.Count != 0) return true;
            _tasks.Remove(owner);
            return false;
        }
    }
}
