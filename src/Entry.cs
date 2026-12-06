using System.Diagnostics;
using System.Text.Json.Nodes;
using Godot;
using HarmonyLib;
using MegaCrit.Sts2.Core.Entities.Merchant;
using MegaCrit.Sts2.Core.Modding;
using MegaCrit.Sts2.Core.Nodes;
using MegaCrit.Sts2.Core.Nodes.CommonUi;
using MegaCrit.Sts2.Core.Nodes.Screens;
using MegaCrit.Sts2.Core.Nodes.Screens.Capstones;
using MegaCrit.Sts2.Core.Nodes.Screens.Map;
using MegaCrit.Sts2.Core.Nodes.Screens.Overlays;
using MegaCrit.Sts2.Core.Nodes.Screens.Shops;
using MegaCrit.Sts2.Core.Runs;
using SpireAdvisor.Advisor;
using SpireAdvisor.Decisions;
using SpireAdvisor.Game;
using SpireAdvisor.Net;
using SpireHost.Driver;
using Environment = System.Environment;

namespace SpireChoiceDelta;

[ModInitializer("Init")]
public static class Entry
{
    internal static readonly string ModDir = Path.GetDirectoryName(typeof(Entry).Assembly.Location)!;
    private static readonly string DataDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "SpireChoiceDelta");
    private static Snapshot? _snapshot;
    private static PreviewPanel? _panel;
    private static ChoiceHighlights? _highlights;
    private static Worker? _worker;
    private static long _captureId, _queryId, _wantedQuery, _requestedCapture, _displayCapture;
    private static string _requestedKey = "", _activeKey = "";
    private static bool _visible = true;
    private static bool _details;
    private static double _retryAt;
    private static readonly Stopwatch Clock = Stopwatch.StartNew();
    private static int? _shopGold, _removalPrice;
    private static string _shopGame = "";
    private static int _shopFloor = -1;
    private static object? _panelShopScope;
    private static Preparation? _preparation;
    private static bool _workSuspended;
    internal static SamplingConfig Sampling { get; private set; } = null!;

    private sealed class Preparation : IDisposable
    {
        internal readonly long CaptureId;
        internal readonly double AvailableAt;
        internal readonly JsonObject Meta;
        internal IEnumerator<int>? Steps;
        internal bool Ready;
        internal long ValidateAfterScan;
        internal double TotalMs,MaxSliceMs;
        internal int Slices,Moves;
        internal Preparation(Snapshot snapshot,double now)
        { CaptureId=snapshot.CaptureId;AvailableAt=now+0.18;Meta=(JsonObject)snapshot.Meta.DeepClone(); }
        public void Dispose() { Steps?.Dispose();Steps=null; }
    }

    public static void Init()
    {
        try
        {
            Directory.CreateDirectory(DataDir);
            Sampling = new SamplingConfig(Path.Combine(ModDir, "SpireChoiceDelta.config.json"), Log);
            NativeSamplingSettings.Install();
            Harmony h = new("local.spirechoicedelta");
            h.Patch(AccessTools.Method(typeof(AdvisorClient), nameof(AdvisorClient.Post)),
                prefix: new HarmonyMethod(typeof(Entry), nameof(Capture)) { priority = Priority.Last });
            h.Patch(AccessTools.Method(typeof(AdvisorLoop), nameof(AdvisorLoop.OnFrame)),
                postfix: new HarmonyMethod(typeof(Entry), nameof(Tick)));
            TransformContext.Install(h);
            HotkeyRuntime.Install(h);
            // This addon owns its setting and file; the original advisor's
            // settings window merely hosts the extra control.
            try
            {
                h.Patch(AccessTools.Method(typeof(SpireAdvisor.Ui.SettingsPanel), nameof(SpireAdvisor.Ui.SettingsPanel.RefreshFromConfig)),
                    postfix: new HarmonyMethod(typeof(SamplingSettings), nameof(SamplingSettings.Refresh)));
            }
            catch (Exception e) { Log("Settings integration unavailable; edit SpireChoiceDelta.config.json: " + e.Message); }
            AppDomain.CurrentDomain.ProcessExit += (_, _) => _worker?.Dispose();
            Log("Initialized 0.2.24; absolute/delta win rates and calculation-method display; evaluation patches installed.");
        }
        catch (Exception e) { Log("Initialization failed: " + e); }
    }

    private static void Capture(Request r)
    {
        var captureWatch=Stopwatch.StartNew();
        try
        {
            if (r.Header["op"]?.ToString() != "infer" || r.Frame.Length < 640) return;
            AdvisorLoop? loop = SpireAdvisor.Entry.Loop;
            Decision? d = loop?.AskDecision;
            if (d == null || d.Kind == DecisionKind.Combat || BitConverter.ToInt32(r.Frame, (16 + 19)*4) != 0)
            {
                _worker?.Cancel();_preparation?.Dispose();_preparation=null;
                _snapshot = null;
                return;
            }
            string game = r.Header["game"]?.ToString() ?? "";
            int floor = BitConverter.ToInt32(r.Frame, (16 + 11)*4);
            int seat = BitConverter.ToInt32(r.Frame, (16 + 5)*4);
            int seatsOffset = BitConverter.ToInt32(r.Frame, (80 + 3)*4);
            int gold = BitConverter.ToInt32(r.Frame, seatsOffset + (seat*32 + 8)*4);
            JsonObject meta = new();
            if (d.Kind == DecisionKind.Shop)
            {
                _shopGold = gold;
                _shopGame = game;
                _shopFloor = floor;
                _removalPrice = null;
                foreach (var action in d.Actions)
                {
                    if (action.Source.Kind == RefKind.ShopEntry && action.Source.Object?.GetType().Name == "MerchantCardRemovalEntry")
                    {
                        _removalPrice = action.Source.ShopEntry.Cost;
                        break;
                    }
                }
            }
            if (d.Kind == DecisionKind.CardSelect && d.SubKind == (int)CardSelectKind.DeckRemoval)
            {
                bool fromShop = _shopGame == game && _shopFloor == floor && _removalPrice.HasValue;
                // Parent context also handles starting/reloading on a removal screen.
                string roomType = d.Episode.Run.CurrentRoom?.GetType().Name ?? "";
                bool shopContext = roomType.Contains("Merchant", StringComparison.OrdinalIgnoreCase);
                meta["shop_removal"] = fromShop || shopContext;
                if (fromShop && _shopGold.HasValue)
                {
                    int price = _removalPrice.GetValueOrDefault();
                    int paid = _shopGold.Value - gold;
                    if (paid == 0) meta["pending_price"] = price;
                    else if (paid == price) meta["pending_price"] = 0;
                }
            }
            byte[] previewBytes=r.Frame;
            try { (d,previewBytes)=FollowupPreviews.ExpandPotions(d,r.Frame,meta,loop!); }
            catch(Exception e) { Log("Potion replacement preview: "+e); }
            meta["show_potion_discards"]=false;
            try { meta["show_potion_discards"]=ChoiceVisibility.HasPotionOffer(d); }
            catch(Exception e) { Log("Potion offer visibility: "+e.Message); }
            string[] labels = Enumerable.Range(0, d.Actions.Count).Select(i => Labels.Of(d, i)).ToArray();
            if (d.Context is CardSelectContext selection)
            {
                meta["selection_source"] = selection.SourceModel?.Id.Entry ?? "";
                meta["selection_prompt"] = selection.PromptKey;
            }
            // Scanner reuses Decision, Actions and ShopContext. Freeze the row
            // order and item identities before a later scan can overwrite them.
            object? shopScope=d.Kind==DecisionKind.Shop && d.Context is ShopContext shop
                ? (game,floor,new ReferenceIdentity(shop.Inventory)) : null;
            object[] actionKeys=d.Actions.Select(ActionIdentity).ToArray();
            var choices=DecisionSnapshots.Copy(d);
            _worker?.Cancel();
            _preparation?.Dispose();
            _snapshot = new Snapshot(++_captureId, (byte[])previewBytes.Clone(), labels, game,
                FrameSource.ContentHash(r.Frame), meta,choices,shopScope,actionKeys,d.Episode.Run.CurrentRoom);
            _preparation=new Preparation(_snapshot,Clock.Elapsed.TotalSeconds);
            if(captureWatch.Elapsed.TotalMilliseconds>=8)
                Log($"Capture {d.Kind}: {captureWatch.Elapsed.TotalMilliseconds:F1} ms; actions={labels.Length}");
        }
        catch (Exception e)
        {
            _worker?.Cancel();_preparation?.Dispose();_preparation=null;
            _snapshot = null;
            Log("Capture failed: " + e.Message);
        }
    }

    private static void Tick(AdvisorLoop __instance)
    {
        try
        {
            var hotkeys=HotkeyRuntime.Poll();
            if(hotkeys.Toggle) _visible=!_visible;
            if(hotkeys.Details) _details=!_details;
            HotkeyHints.Refresh(__instance);
            _panel ??= new PreviewPanel(((SceneTree)Engine.GetMainLoop()).Root);
            _highlights ??= new ChoiceHighlights(((SceneTree)Engine.GetMainLoop()).Root);
            Snapshot? s = _snapshot;
            JsonObject? reply = __instance.AskReply;
            bool current = s != null && __instance.AskDecision != null &&
                __instance.DecisionHash == s.Hash;
            if(!current || !_visible) SuspendWork();
            else _workSuspended=false;
            bool keepShop=!current && _visible && s is not null && CanKeepShopDisplay(__instance,s);
            _panel.Visible = (current||keepShop) && _visible && _details;
            _highlights.Visible = (current||keepShop) && _visible;
            if(keepShop)
            {
                // Purchase animations may suspend scanning. Only redraw the
                // verified old shop; an old AI reply cannot start/commit work.
                _highlights.Update(__instance,Clock.Elapsed.TotalSeconds,s!.Choices);
                return;
            }
            if (!current || !_visible) return;
            _preparation??=new Preparation(s!,Clock.Elapsed.TotalSeconds);
            AdvancePreparation(__instance,s!);
            s=_snapshot!;
            string model = reply?["model_file"]?.ToString() ?? "";
            int version = reply?["version"]?.GetValue<int>() ?? -1;
            int samplingCount = Sampling.Count;
            string key = $"{s!.CaptureId}/{model}/{version}/{Sampling.Revision}/{samplingCount}";
            if (key != _activeKey)
            {
                _activeKey = key;
                _requestedKey = "";
                _wantedQuery = ++_queryId;
                _worker?.Cancel();
                _retryAt = 0;
                BeginEvaluation(s);
            }
            // Keep matching old shop values visible even while the original AI
            // is fetching the new model reply. Never submit using an old reply.
            if(reply is null)
            {
                _highlights.Update(__instance,Clock.Elapsed.TotalSeconds,s.Choices);
                return;
            }
            if(_preparation is not { Ready:true } preparation || __instance.ScanGeneration<=preparation.ValidateAfterScan)
            {
                _highlights.Update(__instance,Clock.Elapsed.TotalSeconds,s.Choices);
                return;
            }
            _worker ??= new Worker(ModDir, SpireAdvisor.Entry.ModDir, SpireAdvisor.Entry.Config.ServerHost,
                SpireAdvisor.Entry.Config.ServerPort, Log);
            if (_worker.TakeResult() is JsonObject result && result["serial"]?.GetValue<long>() == _wantedQuery &&
                _requestedCapture==s.CaptureId && _requestedKey==key)
            {
                if (result["ok"]?.GetValue<bool>() == true)
                {
                    _panel.ShowResult(result, reply);
                    _highlights.SetResult(result);
                    _panelShopScope=s.ShopScope;
                    var missing = result["rows"]!.AsArray().OfType<JsonObject>().Where(r=>r["pwin"]==null && r["hidden"]?.GetValue<bool>()!=true)
                        .Select(r=>$"{r["label"]}: {r["note"]}").Take(16);
                    int numeric=result["rows"]!.AsArray().OfType<JsonObject>().Count(r=>r["pwin"]!=null);
                    int shown=result["rows"]!.AsArray().OfType<JsonObject>().Count(r=>r["hidden"]?.GetValue<bool>()!=true);
                    Log($"Preview {s.Choices.Kind}/{s.Choices.SubKind} numeric={numeric}/{shown} elapsed={result["elapsed_ms"]} ms stats={result["performance"]?.ToJsonString()}: " + string.Join(" | ",missing));
                }
                else
                {
                    _panel.ShowMessage("暂无法评估：" + result["error"]?.ToString());
                    _panelShopScope=null;
                    _highlights.SetError(s.Labels.Length,result["error"]?.ToString() ?? "评估失败");
                    _requestedKey = "";
                    _retryAt = Clock.Elapsed.TotalSeconds + 5;
                }
            }
            if (key != _requestedKey && Clock.Elapsed.TotalSeconds >= _retryAt)
            {
                _requestedKey = key;
                _requestedCapture = s.CaptureId;
                _wantedQuery = ++_queryId;
                BeginEvaluation(s);
                long serial=_wantedQuery;
                Snapshot submitted=s;
                JsonObject submittedMeta=(JsonObject)submitted.Meta.DeepClone();
                submittedMeta["sampling_count"]=samplingCount;
                _worker.Post(serial,()=>new JsonObject
                {
                    ["serial"] = serial,
                    ["game"] = submitted.Game,
                    ["frame"] = Convert.ToBase64String(submitted.Bytes),
                    ["labels"] = new JsonArray(submitted.Labels.Select(v => (JsonNode?)JsonValue.Create(v)).ToArray()),
                    ["meta"] = submittedMeta,
                    ["model_file"] = model,
                    ["version"] = version
                });
            }
            _highlights.Update(__instance,Clock.Elapsed.TotalSeconds,s.Choices);
        }
        catch (Exception e)
        {
            _panel?.ShowMessage("预览暂不可用（详情见 choice.log）");
            // Bound repeated error logging from a per-frame callback.
            if (Clock.Elapsed.TotalSeconds >= _retryAt)
            {
                Log("Preview: " + e);
                _retryAt = Clock.Elapsed.TotalSeconds + 10;
            }
        }
    }

    private static void SuspendWork()
    {
        if(_workSuspended)return;
        _workSuspended=true;
        _worker?.Cancel();_requestedKey="";_wantedQuery=++_queryId;
        if(_preparation is { Ready:false }) { _preparation.Dispose();_preparation=null; }
    }

    private static void AdvancePreparation(AdvisorLoop loop,Snapshot snapshot)
    {
        Preparation p=_preparation!;
        if(p.CaptureId!=snapshot.CaptureId)throw new InvalidOperationException("Preview preparation generation mismatch.");
        if(p.Ready || Clock.Elapsed.TotalSeconds<p.AvailableAt)return;
        var watch=Stopwatch.StartNew();
        try
        {
            p.Steps??=FollowupPreviews.Steps(snapshot.Choices,snapshot.Bytes,p.Meta,loop).GetEnumerator();
            int moves=0;
            do
            {
                p.Moves++;moves++;
                if(!p.Steps.MoveNext()) { p.Ready=true;break; }
            } while(watch.Elapsed.TotalMilliseconds<2 && moves<3);
        }
        catch(Exception e)
        {
            p.Ready=true;
            p.Meta["preview_prepare_error"]=e.Message;
            Log("Follow-up preview: "+e);
        }
        p.Slices++;p.TotalMs+=watch.Elapsed.TotalMilliseconds;
        p.MaxSliceMs=Math.Max(p.MaxSliceMs,watch.Elapsed.TotalMilliseconds);
        if(p.Ready)
        {
            p.Dispose();p.ValidateAfterScan=loop.ScanGeneration;
            _snapshot=snapshot with { Meta=p.Meta };
            // No data prepared from a changed live model may be submitted:
            // require a subsequent original-AI scan to confirm the same hash.
            Log($"Prepare {snapshot.Choices.Kind}/{snapshot.Choices.SubKind}: cpu={p.TotalMs:F1} ms max_slice={p.MaxSliceMs:F1} ms slices={p.Slices} units={p.Moves}");
        }
    }

    private static void BeginEvaluation(Snapshot s)
    {
        _displayCapture=s.CaptureId;
        bool retained=_highlights!.BeginEvaluation(s.ShopScope,s.ActionKeys);
        if(!retained || !Equals(_panelShopScope,s.ShopScope))
        {
            _panel!.ShowMessage("正在计算胜率");
            _panelShopScope=null;
        }
    }

    private static bool CanKeepShopDisplay(AdvisorLoop loop,Snapshot s)
    {
        if(_displayCapture!=s.CaptureId || s.Choices.Kind!=DecisionKind.Shop || s.Choices.Context is not ShopContext shop ||
            loop.LastScan is not { State:ScanState.Busy,Note:"purchase" })return false;
        var manager=RunManager.Instance;
        var run=manager.DebugOnlyGetState();
        if(!ReferenceEquals(run,s.Choices.Episode.Run) || !ReferenceEquals(run?.CurrentRoom,s.Room) ||
            manager.HasRunEnded || manager.IsChangingRooms || manager.IsPaused ||
            NOverlayStack.Instance?.Peek() is not null || NModalContainer.Instance?.OpenModal is not null ||
            NCapstoneContainer.Instance?.InUse==true || NMapScreen.Instance is { IsOpen:true } or { IsTraveling:true })return false;
        if(NRun.Instance is not {} root || !GodotObject.IsInstanceValid(root))return false;
        return Assist.FindAll<NMerchantInventory>(root).Any(inv=>GodotObject.IsInstanceValid(inv) &&
            inv.IsVisibleInTree() && inv.IsOpen && ReferenceEquals(inv.Inventory,shop.Inventory));
    }

    internal static object ActionIdentity(LegalAction action) =>
        (action.Verb,action.Seat,RefIdentity(action.Source),RefIdentity(action.Target),action.Aux,action.Flags);

    private static object RefIdentity(GameRef reference)
    {
        object? item=reference.Object switch
        {
            MerchantCardEntry card=>card.CreationResult?.Card,
            MerchantRelicEntry relic=>relic.Model,
            MerchantPotionEntry potion=>potion.Model,
            _=>null
        };
        if(reference.Kind==RefKind.PotionSlot)
        {
            var slots=reference.PotionOwner.PotionSlots;
            if(reference.Index>=0 && reference.Index<slots.Count)item=slots[reference.Index];
        }
        // Shop entry ordinals may shift after purchase; the actual item must
        // still match so restocking a slot cannot reuse the sold item's score.
        int index=reference.Kind==RefKind.ShopEntry ? 0 : reference.Index;
        return (reference.Kind,new ReferenceIdentity(reference.Object),index,new ReferenceIdentity(item));
    }

    internal static void Log(string text)
    {
        try { File.AppendAllText(Path.Combine(DataDir, "choice.log"), DateTime.Now.ToString("O") + " " + text + Environment.NewLine); }
        catch { }
    }

    private sealed record Snapshot(long CaptureId, byte[] Bytes, string[] Labels, string Game, ulong Hash, JsonObject Meta,
        Decision Choices,object? ShopScope,object[] ActionKeys,object? Room);
}
