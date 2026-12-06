using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.Loader;

// Loads types and exercises task bookkeeping only. Never obtains a relic,
// constructs a live run, patches a method, or generates a random card.
string game = Path.GetFullPath(args[0]);
string addon = Path.GetFullPath(args[1]);
string[] paths = { Path.Combine(game, "data_sts2_windows_x86_64"), Path.Combine(game, "mods", "SpireAdvisor"), Path.GetDirectoryName(addon)! };
AssemblyLoadContext.Default.Resolving += (_, name) =>
{
    foreach (var path in paths)
    {
        string file = Path.Combine(path, name.Name + ".dll");
        if (File.Exists(file)) return AssemblyLoadContext.Default.LoadFromAssemblyPath(file);
    }
    return null;
};
var mod = AssemblyLoadContext.Default.LoadFromAssemblyPath(addon);
var sts = AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(paths[0], "sts2.dll"));
var advisor = AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(paths[1], "SpireAdvisor.dll"));
const BindingFlags Methods = BindingFlags.NonPublic | BindingFlags.Instance;
var pendingType = mod.GetType("SpireChoiceDelta.PendingTransformTasks", true)!;
object pending = Activator.CreateInstance(pendingType, true)!;
var add = pendingType.GetMethod("Add", Methods)!;
var contains = pendingType.GetMethod("Contains", Methods)!;
void Add(object who, Task task) => add.Invoke(pending, new[] { who, task });
bool Active(object who) => (bool)contains.Invoke(pending, new[] { who })!;
void Check(bool condition, string message) { if (!condition) throw new Exception(message); }

object owner = new(), stranger = new();
var first = new TaskCompletionSource();
Add(owner, first.Task);
Check(Active(owner) && !Active(stranger), "Pending task leaked to a different player");
var second = new TaskCompletionSource();
Add(owner, second.Task);
first.SetResult();
Check(Active(owner), "Completing an old task cleared a newer pickup");
second.SetResult();
Check(!Active(owner), "Completed pickup remained active");
Add(owner, Task.CompletedTask);
Add(owner, Task.FromCanceled(new CancellationToken(true)));
var failed = Task.FromException(new InvalidOperationException("fixture"));
_ = failed.Exception;
Add(owner, failed);
Check(!Active(owner), "Terminal tasks activated a transform context");
var cancelled = new TaskCompletionSource();
Add(owner, cancelled.Task);
cancelled.SetCanceled();
Check(!Active(owner), "Cancelled pickup remained active");
Console.WriteLine("PASS: owner isolation, overlapping tasks, completed/failed/cancelled task cleanup");

var contextType = mod.GetType("SpireChoiceDelta.TransformContext", true)!;
var scope = contextType.GetField("Pending", BindingFlags.Static | BindingFlags.NonPublic)!.GetValue(null)!;
var upgrades = contextType.GetMethod("UpgradesRandomResult", BindingFlags.Static | BindingFlags.NonPublic)!;
var player = RuntimeHelpers.GetUninitializedObject(sts.GetType("MegaCrit.Sts2.Core.Entities.Players.Player", true)!);
var player2 = RuntimeHelpers.GetUninitializedObject(player.GetType());
var selectionType = advisor.GetType("SpireHost.Driver.CardSelectContext", true)!;
var selection = Activator.CreateInstance(selectionType)!;
var kind = selectionType.GetField("Kind")!;
var selectedPlayer = selectionType.GetField("Player")!;
kind.SetValue(selection, Enum.ToObject(kind.FieldType, 8));
selectedPlayer.SetValue(selection, player);
bool Upgraded() => (bool)upgrades.Invoke(null, new[] { selection })!;
Check(!Upgraded(), "Owning no active Astrolabe should not imply upgraded transformation");
var task = new TaskCompletionSource();
add.Invoke(scope, new[] { player, task.Task });
Check(Upgraded(), "A context-free native Astrolabe selector lost its upgrade effect");
selectedPlayer.SetValue(selection, player2);
Check(!Upgraded(), "Astrolabe selection matched the wrong player");
selectedPlayer.SetValue(selection, player);
kind.SetValue(selection, Enum.ToObject(kind.FieldType, 9));
Check(!Upgraded(), "An enchant selector was treated as random transformation");
kind.SetValue(selection, Enum.ToObject(kind.FieldType, 8));
selectionType.GetField("SourceModel")!.SetValue(selection,
    RuntimeHelpers.GetUninitializedObject(sts.GetType("MegaCrit.Sts2.Core.Models.Relics.Mango", true)!));
Check(!Upgraded(), "An explicit other source inherited the Astrolabe effect");
selectionType.GetField("SourceModel")!.SetValue(selection, null);
task.SetResult();
Check(!Upgraded(), "A later ordinary selector inherited the completed Astrolabe effect");
var callback = sts.GetType("MegaCrit.Sts2.Core.Models.Relics.Astrolabe", true)!.GetMethod("AfterObtained", Type.EmptyTypes)!;
Check(callback.ReturnType == typeof(Task), "Real game callback no longer matches the observing postfix");
Console.WriteLine("PASS: native selector detection, kind/source guards, lifecycle expiry and real callback signature");
