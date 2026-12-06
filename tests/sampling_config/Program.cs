using System.Text.Json.Nodes;
using SpireChoiceDelta;
using Godot;

int checks=0;
void Assert(bool condition,string message) { if(!condition)throw new Exception(message);checks++; }
string root=Path.Combine(AppContext.BaseDirectory,"runtime",Guid.NewGuid().ToString("N"));
Directory.CreateDirectory(root);
string file=Path.Combine(root,"SpireChoiceDelta.config.json");
var log=new List<string>();
var config=new SamplingConfig(file,log.Add);
var changes=new List<int>();config.Changed+=changes.Add;
Assert(config.Count==16 && config.Revision==0,"default setting or initial revision is wrong");
Assert(JsonNode.Parse(File.ReadAllText(file))!["sampling_count"]!.GetValue<int>()==16,"default not persisted");
Assert(config.SetCount(64) is null && config.Count==64 && config.Revision==1,"live update did not increment revision");
Assert(new SamplingConfig(file,log.Add).Count==64,"configured value did not survive reload");
config.SetCount(64);
Assert(config.Revision==1,"unchanged value unnecessarily invalidated evaluation");
Assert(changes.SequenceEqual(new[]{64}),"settings bridges must be notified exactly once per actual change");
config.SetCount(0);
Assert(config.Count==1,"lower bound not enforced");
config.SetCount(int.MaxValue);
Assert(config.Count==256,"upper bound not enforced");
File.WriteAllText(file,"{\"sampling_count\":32,\"future_setting\":true}");
long revision=config.Revision;
config.Reload();
Assert(config.Count==32 && config.Revision==revision+1,"manual file edit not reloaded");
Assert(changes.Last()==32,"manual reload did not synchronize settings bridge");
config.SetCount(48);
Assert(JsonNode.Parse(File.ReadAllText(file))!["future_setting"]!.GetValue<bool>(),"unknown setting lost when saving");
foreach(string invalid in new[]{"{", "[]", "{\"sampling_count\":\"16\"}","{\"sampling_count\":1.5}"})
{
    File.WriteAllText(file,invalid);
    revision=config.Revision;config.Reload();
    Assert(config.Count==48 && config.Revision==revision,"invalid file replaced a working setting");
    Assert(File.ReadAllText(file)==invalid,"reading invalid config overwrote user contents");
}
File.WriteAllText(file,"{}");config.Reload();
Assert(config.Count==16,"missing key not defaulted");
File.WriteAllText(file,"{\"sampling_count\":-10}");config.Reload();
Assert(config.Count==1,"out-of-range file input not normalized");
string directoryPath=Path.Combine(root,"not-a-file");Directory.CreateDirectory(directoryPath);
var cannotSave=new SamplingConfig(directoryPath,log.Add);
Assert(cannotSave.SetCount(64) is not null && cannotSave.Count==64,"save failure not reported while preserving live setting");
Assert(log.Count>=5,"invalid files/save failures not logged");

string hotkeyFile=Path.Combine(root,"hotkeys.json");
File.WriteAllText(hotkeyFile,"{\"sampling_count\":37,\"future_setting\":\"retained\"}");
var hotkeys=new SamplingConfig(hotkeyFile,log.Add);
Assert(hotkeys.ToggleHotkey=="F3" && hotkeys.DetailsHotkey=="Shift+F3" && hotkeys.SettingsHotkey=="F11",
    "existing sampling-only file did not receive shortcut defaults");
Assert(hotkeys.Count==37 && hotkeys.HotkeyRevision==0,"hotkey migration modified sampling or notified a change");
int hotkeyChanges=0;hotkeys.HotkeysChanged+=()=>hotkeyChanges++;
long evaluationRevision=hotkeys.Revision;
Assert(hotkeys.SetHotkey("toggle_hotkey","shift + ctrl + h") is null && hotkeys.ToggleHotkey=="Ctrl+Shift+H",
    "combo normalization/live hotkey setting failed");
Assert(hotkeys.HotkeyRevision==1 && hotkeyChanges==1 && hotkeys.Revision==evaluationRevision,
    "shortcut change must notify once without recalculating win rates");
Assert(hotkeys.SetHotkey("toggle_hotkey","CTRL+SHIFT+H") is null && hotkeys.HotkeyRevision==1 && hotkeyChanges==1,
    "equivalent shortcut needlessly notified");
var reloadedHotkeys=new SamplingConfig(hotkeyFile,log.Add);
Assert(reloadedHotkeys.ToggleHotkey=="Ctrl+Shift+H" && reloadedHotkeys.Count==37,"shortcut did not persist");
Assert(JsonNode.Parse(File.ReadAllText(hotkeyFile))!["future_setting"]!.GetValue<string>()=="retained","hotkey save lost unknown config");
string beforeInvalid=File.ReadAllText(hotkeyFile);
Assert(hotkeys.SetHotkey("details_hotkey","Shift+Ctrl+H") is not null && hotkeys.DetailsHotkey=="Shift+F3" &&
    File.ReadAllText(hotkeyFile)==beforeInvalid,"conflicting hotkey damaged live or persisted configuration");
foreach(string invalid in new[]{"", "Ctrl", "Shift+Alt", "Ctrl++H", "Ctrl+Ctrl+H", "X+Y", "9999999", "4194306", "None+F3", "Unknown", "Special", "Escape", "Ctrl+Esc", "F0", "F36", "F3, F4"})
{
    Assert(!HotkeyBinding.TryParse(invalid,out _,out _),"invalid shortcut accepted: "+invalid);
    Assert(hotkeys.SetHotkey("toggle_hotkey",invalid) is not null && hotkeys.ToggleHotkey=="Ctrl+Shift+H" &&
        File.ReadAllText(hotkeyFile)==beforeInvalid,"invalid shortcut modified configuration: "+invalid);
}
Assert(hotkeys.SetHotkey("made_up_key","F12") is not null,"unknown configuration field accepted");
Assert(hotkeys.SetHotkey("toggle_hotkey","None") is null && hotkeys.SetHotkey("details_hotkey","none") is null,
    "multiple unbound actions should be allowed");
Assert(hotkeys.SetHotkey("settings_hotkey","Alt+1") is null && hotkeys.SettingsHotkey=="Alt+1","digit shortcut failed");
Assert(HotkeyBinding.TryParse("Alt+Key1",out var digit,out _) && digit.Text=="Alt+1" && digit.Key==Key.Key1,"digit alias not canonical");
Assert(HotkeyBinding.TryParse("win + Return",out var win,out _) && win.Text=="Meta+Enter","modifier/key aliases failed");
Assert(HotkeyBinding.TryParse("F3",out var plain,out _),"default parser failed");
Assert(HotkeyBinding.TryParse("Shift+F3",out var shifted,out _),"shifted default parser failed");
var pressed=new HashSet<Key>{Key.F3};
Assert(plain.Matches(pressed.Contains) && !shifted.Matches(pressed.Contains),"plain F3 did not match exactly");
pressed.Add(Key.Shift);
Assert(!plain.Matches(pressed.Contains) && shifted.Matches(pressed.Contains),"Shift+F3 also activated the unmodified action");
pressed.Add(Key.Alt);
Assert(!shifted.Matches(pressed.Contains),"extra modifier must not activate a shortcut");
Assert(HotkeyBinding.TryParse("None",out var disabled,out _) && !disabled.Matches(_=>true),"disabled shortcut matched input");
Assert(HotkeyBinding.TryParse("Ctrl+Alt+Shift+Meta+H",out var full,out _),"full modifier combination rejected");
pressed=new HashSet<Key>{Key.Ctrl,Key.Alt,Key.Shift,Key.Meta,Key.H};
Assert(full.Matches(pressed.Contains),"full combination failed to match");
pressed.Remove(Key.H);Assert(!full.Matches(pressed.Contains),"modifier-only input matched");

foreach(string invalidDocument in new[]{"{\"toggle_hotkey\":false}","{\"toggle_hotkey\":null}","{\"toggle_hotkey\":\"Shift\"}",
    "{\"sampling_count\":99,\"toggle_hotkey\":\"F11\"}","{\"toggle_hotkey\":\"F5\",\"details_hotkey\":\"F5\"}"})
{
    long beforeRevision=hotkeys.HotkeyRevision;
    File.WriteAllText(hotkeyFile,invalidDocument);hotkeys.Reload();
    Assert(hotkeys.ToggleHotkey=="None" && hotkeys.SettingsHotkey=="Alt+1" && hotkeys.HotkeyRevision==beforeRevision &&
        hotkeys.Count==37 && hotkeys.Revision==evaluationRevision,"invalid file destroyed an existing working configuration");
    Assert(File.ReadAllText(hotkeyFile)==invalidDocument,"invalid file was overwritten during read");
}
// A valid whole-file swap is applied atomically, without transient collision.
File.WriteAllText(hotkeyFile,"{\"sampling_count\":37,\"toggle_hotkey\":\"F11\",\"details_hotkey\":\"F3\",\"settings_hotkey\":\"Shift+F3\"}");
long beforeSwap=hotkeys.HotkeyRevision;int beforeEvents=hotkeyChanges;hotkeys.Reload();
Assert(hotkeys.ToggleHotkey=="F11" && hotkeys.DetailsHotkey=="F3" && hotkeys.SettingsHotkey=="Shift+F3" &&
    hotkeys.HotkeyRevision==beforeSwap+1 && hotkeyChanges==beforeEvents+1,"whole-file key swap was not atomic");
Assert(hotkeys.ResetHotkeys() is null && hotkeys.ToggleHotkey=="F3" && hotkeys.DetailsHotkey=="Shift+F3" && hotkeys.SettingsHotkey=="F11",
    "reset failed when current key assignments conflict with individual defaults");
Assert(hotkeys.Revision==evaluationRevision,"hotkey reset recalculated win rates");
beforeSwap=hotkeys.HotkeyRevision;hotkeys.ResetHotkeys();
Assert(hotkeys.HotkeyRevision==beforeSwap,"reset to existing defaults notified a change");
Assert(cannotSave.SetHotkey("toggle_hotkey","F12") is not null && cannotSave.ToggleHotkey=="F12",
    "failed hotkey save lost live value or hid the persistence error");
// Display changes persist independently of inference and shortcut revisions.
string displayFile=Path.Combine(root,"display.json");
File.WriteAllText(displayFile,"""{"sampling_count":37,"toggle_hotkey":"Ctrl+H","future_setting":true}""");
var display=new SamplingConfig(displayFile,log.Add);
Assert(display.DisplayMode==WinRateMode.Delta && !display.ShowCalculationMethod && display.DisplayRevision==0,
    "upgrading an old config changed its existing compact delta display");
int displayEvents=0;display.DisplayChanged+=()=>displayEvents++;
long beforeDisplayEvaluation=display.Revision,beforeDisplayHotkeys=display.HotkeyRevision;
Assert(display.SetDisplay(WinRateMode.AfterChoice,true) is null && display.DisplayRevision==1 && displayEvents==1,
    "display switch did not notify exactly once");
Assert(display.Count==37 && display.ToggleHotkey=="Ctrl+H" && display.Revision==beforeDisplayEvaluation &&
    display.HotkeyRevision==beforeDisplayHotkeys,"display switch changed sampling/hotkeys or scheduled inference");
var savedDisplay=new SamplingConfig(displayFile,log.Add);
Assert(savedDisplay.DisplayMode==WinRateMode.AfterChoice && savedDisplay.ShowCalculationMethod,
    "display options did not survive restart");
Assert(JsonNode.Parse(File.ReadAllText(displayFile))!["future_setting"]!.GetValue<bool>(),"display save lost unknown settings");
display.SetDisplay(WinRateMode.AfterChoice,true);
Assert(display.DisplayRevision==1 && displayEvents==1,"same display settings notified/repainted again");
string savedDisplayText=File.ReadAllText(displayFile);
Assert(display.SetDisplay((WinRateMode)99,false) is not null && File.ReadAllText(displayFile)==savedDisplayText &&
    display.DisplayMode==WinRateMode.AfterChoice && display.ShowCalculationMethod,"invalid mode changed settings");
foreach(string invalid in new[]{"""{"sampling_count":99,"win_rate_display":"bogus"}""",
    """{"win_rate_display":null}""", """{"win_rate_display":1}""",
    """{"win_rate_display":"delta","show_calculation_method":"true"}""", """{"show_calculation_method":null}"""})
{
    File.WriteAllText(displayFile,invalid);display.Reload();
    Assert(display.DisplayMode==WinRateMode.AfterChoice && display.ShowCalculationMethod && display.Count==37 &&
        display.ToggleHotkey=="Ctrl+H" && display.DisplayRevision==1 && File.ReadAllText(displayFile)==invalid,
        "invalid display file replaced working settings or rewrote user data");
}
File.WriteAllText(displayFile,savedDisplayText.Replace("after_choice","delta").Replace("\"show_calculation_method\": true","\"show_calculation_method\": false"));
display.Reload();
Assert(display.DisplayMode==WinRateMode.Delta && !display.ShowCalculationMethod && display.DisplayRevision==2 && displayEvents==2 &&
    display.Revision==beforeDisplayEvaluation,"manual display edit did not refresh independently of inference");
Assert(cannotSave.SetDisplay(WinRateMode.AfterChoice,true) is not null && cannotSave.DisplayMode==WinRateMode.AfterChoice &&
    cannotSave.ShowCalculationMethod,"display save failure discarded live preferences or concealed the error");

// Check real result shapes, including bounded additive transformations. A
// positive change can still be a red probability and a negative one green.
JsonObject Row(string json)=>(JsonObject)JsonNode.Parse(json)!;
var improving=Row("""{"pwin":0.42,"delta_pp":3}""");
Assert(WinRateDisplay.Value(improving,WinRateMode.AfterChoice)=="胜率42.0%" &&
    WinRateDisplay.Value(improving,WinRateMode.Delta)=="胜率+3%","absolute mode confused probability with delta");
Assert(WinRateDisplay.ValueColor(improving,WinRateMode.AfterChoice)==WinRateDisplay.Negative &&
    WinRateDisplay.ValueColor(improving,WinRateMode.Delta)==WinRateDisplay.Positive,"positive delta incorrectly colored a below-50% probability green");
var declining=Row("""{"pwin":0.62,"delta_pp":-3}""");
Assert(WinRateDisplay.ValueColor(declining,WinRateMode.AfterChoice)==WinRateDisplay.Positive &&
    WinRateDisplay.ValueColor(declining,WinRateMode.Delta)==WinRateDisplay.Negative,"negative delta incorrectly colored an above-50% probability red");
Assert(WinRateDisplay.ProbabilityColor(.5)==WinRateDisplay.Neutral && WinRateDisplay.ProbabilityColor(.4999)==WinRateDisplay.Negative &&
    WinRateDisplay.ProbabilityColor(.5001)==WinRateDisplay.Positive,"50% boundary is not exact and neutral");
var additive=Row("""{"pwin":1,"delta_pp":130,"additive_score":1.7,"additive_transform":true,"aggregation":"mean","sampled":true,"partial":true}""");
Assert(WinRateDisplay.Value(additive,WinRateMode.AfterChoice)=="胜率100.0%" && WinRateDisplay.Value(additive,WinRateMode.Delta)=="胜率+130%",
    "absolute mode reconstructed an unbounded probability or lost the independent delta");
Assert(WinRateDisplay.Method(additive)=="（抽样）（叠加）（部分）","sampled/partial additive calculation lost its provenance");
Assert(WinRateDisplay.Method(improving)=="（直算）" && WinRateDisplay.Method(Row("""{"pwin":0.4,"aggregation":"mean"}"""))=="（平均）",
    "deterministic and fully averaged results are indistinguishable");
Assert(WinRateDisplay.Method(Row("""{"pwin":0.4,"aggregation":"mean","sampled":true}"""))=="（抽样）",
    "sampled mean mislabeled as exhaustive average");
Assert(WinRateDisplay.Method(Row("""{"pwin":0.4,"best_followup":"升级打击"}"""))=="（最优）" &&
    WinRateDisplay.Method(Row("""{"pwin":0.4,"aggregation":"max","partial":true}"""))=="（最优）（部分）",
    "target/portfolio selection or incomplete coverage lost its label");
var unknown=Row("""{"pwin":null,"delta_pp":null,"note":"待揭示"}""");
Assert(WinRateDisplay.Value(unknown,WinRateMode.AfterChoice)=="胜率—" && WinRateDisplay.Value(unknown,WinRateMode.Delta)=="胜率—" &&
    WinRateDisplay.Method(unknown)=="" && WinRateDisplay.ValueColor(unknown,WinRateMode.AfterChoice)==WinRateDisplay.Neutral,
    "unavailable result invented a score or a calculation method");
var oldCulture=System.Globalization.CultureInfo.CurrentCulture;
try {
    System.Globalization.CultureInfo.CurrentCulture=System.Globalization.CultureInfo.GetCultureInfo("fr-FR");
    Assert(WinRateDisplay.Probability(.625)=="62.5%" && WinRateDisplay.Value(improving,WinRateMode.Delta)=="胜率+3%",
        "probability formatting changes across system languages");
} finally { System.Globalization.CultureInfo.CurrentCulture=oldCulture; }
Console.WriteLine($"PASS {checks} sampling, hotkey and win-rate display checks");
