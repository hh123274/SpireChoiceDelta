using System.ComponentModel;
using System.Reflection;
using System.Runtime.Loader;
using System.Text.Json.Nodes;

// Checks the real installed BaseLib metadata and generated accessors without
// constructing a Godot object, opening a menu, or writing the game's settings.
string game=Path.GetFullPath(args[0]),addon=Path.GetFullPath(args[1]),basePath=Path.GetFullPath(args[2]);
string[] paths={Path.Combine(game,"data_sts2_windows_x86_64"),Path.Combine(game,"mods","SpireAdvisor"),Path.GetDirectoryName(addon)!,Path.GetDirectoryName(basePath)!};
AssemblyLoadContext.Default.Resolving+=(_,name)=>
{
    foreach(string directory in paths)
    {
        string path=Path.Combine(directory,name.Name+".dll");
        if(File.Exists(path))return AssemblyLoadContext.Default.LoadFromAssemblyPath(path);
    }
    return null;
};
int checks=0;
void Check(bool condition,string message) { if(!condition)throw new Exception(message);checks++; }
var mod=AssemblyLoadContext.Default.LoadFromAssemblyPath(addon);
Check(!mod.GetReferencedAssemblies().Any(a=>a.Name=="BaseLib"),"Optional settings bridge introduced a hard dependency");
var bridge=mod.GetType("SpireChoiceDelta.NativeSamplingSettings",true)!;
const BindingFlags StaticPrivate=BindingFlags.Static|BindingFlags.NonPublic;
var tryRegister=bridge.GetMethod("TryRegister",StaticPrivate)!;
tryRegister.Invoke(null,new object?[]{null});
Check(!(bool)bridge.GetField("_attempted",StaticPrivate)!.GetValue(null)! &&
    bridge.GetField("_config",StaticPrivate)!.GetValue(null) is null,
    "Missing BaseLib must leave the native configuration disabled");
Check(!AppDomain.CurrentDomain.GetAssemblies().Any(a=>a.GetName().Name=="BaseLib"),
    "Missing optional mod must not be loaded from disk");
var baseLib=AssemblyLoadContext.Default.LoadFromAssemblyPath(basePath);
// The assembly being present does not make a disabled/failed mod available.
var gameAssembly=AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(paths[0],"sts2.dll"));
var gameMod=gameAssembly.GetType("MegaCrit.Sts2.Core.Modding.Mod",true)!;
var manifestType=gameAssembly.GetType("MegaCrit.Sts2.Core.Modding.ModManifest",true)!;
var loadState=gameAssembly.GetType("MegaCrit.Sts2.Core.Modding.ModLoadState",true)!;
foreach(string state in new[]{"None","Failed","Disabled","DisabledDuplicate","AddedAtRuntime"})
{
    var detected=Activator.CreateInstance(gameMod)!;
    var manifest=Activator.CreateInstance(manifestType)!;
    manifestType.GetField("id")!.SetValue(manifest,"BaseLib");
    gameMod.GetField("manifest")!.SetValue(detected,manifest);
    gameMod.GetField("state")!.SetValue(detected,Enum.Parse(loadState,state));
    gameMod.GetField("assemblies")!.SetValue(detected,new List<Assembly>{baseLib});
    bridge.GetMethod("OnModDetected",StaticPrivate)!.Invoke(null,new[]{detected});
    Check(!(bool)bridge.GetField("_attempted",StaticPrivate)!.GetValue(null)! &&
        bridge.GetField("_config",StaticPrivate)!.GetValue(null) is null,
        "Unavailable BaseLib registered its native menu: "+state);
}
var configType=mod.GetType("SpireChoiceDelta.SamplingConfig",true)!;
const BindingFlags Members=BindingFlags.Instance|BindingFlags.NonPublic|BindingFlags.Public;
string directory=Path.Combine(AppContext.BaseDirectory,"runtime",Guid.NewGuid().ToString("N"));
Directory.CreateDirectory(directory);
string configFile=Path.Combine(directory,"SpireChoiceDelta.config.json");
File.WriteAllText(configFile,"{\"sampling_count\":37}");
var config=Activator.CreateInstance(configType,Members,null,new object[]{configFile,(Action<string>)(_=>{})},null)!;
int Count()=>(int)configType.GetProperty("Count",Members)!.GetValue(config)!;
void Set(int value)=>configType.GetMethod("SetCount",Members)!.Invoke(config,new object[]{value});
long Revision()=>(long)configType.GetProperty("Revision",Members)!.GetValue(config)!;
var build=bridge.GetMethod("BuildBaseLibConfigType",BindingFlags.Static|BindingFlags.NonPublic)!;
var generated=(Type)build.Invoke(null,new object?[]{baseLib,(Func<int>)Count,(Action<int>)Set,null})!;
Check(baseLib.GetType("BaseLib.Config.SimpleModConfig",true)!.IsAssignableFrom(generated),"Not a native SimpleModConfig");
Check(generated.GetMethod("SetupConfigUI")!.DeclaringType==generated &&
    generated.GetMethod("SetupConfigUI")!.GetBaseDefinition().DeclaringType!=generated,
    "Native settings must include the shared hotkey editor through the actual UI override");
var property=generated.GetProperty("抽样数量",BindingFlags.Public|BindingFlags.Static)
    ?? throw new Exception("Native slider property missing");
Check(property.PropertyType==typeof(int) && property.CanRead && property.CanWrite,"Native slider property missing");
var slider=property.GetCustomAttributes().Single(a=>a.GetType().FullName=="BaseLib.Config.ConfigSliderAttribute");
double Setting(string name)=>Convert.ToDouble(slider.GetType().GetProperty(name)!.GetValue(slider));
Check(Setting("Min")==1 && Setting("Max")==256 && Setting("Step")==1,"Native slider limits differ from engine settings");
Check(property.GetCustomAttribute<DefaultValueAttribute>()?.Value is int defaultValue && defaultValue==16,"Restore-default metadata must remain 16");
Check((int)property.GetValue(null)! == 37,"Opening native settings lost the existing configured value");
long initialRevision=Revision();
property.SetValue(null,53);
Check(Count()==53 && Revision()==initialRevision+1,"Native slider did not change live evaluation setting");
Check(JsonNode.Parse(File.ReadAllText(configFile))!["sampling_count"]!.GetValue<int>()==53,"Native slider did not persist");
property.SetValue(null,53);
Check(Revision()==initialRevision+1,"Same slider value unnecessarily invalidated evaluation");
Set(84);
Check((int)property.GetValue(null)! == 84,"F11 change did not appear in native config property");
property.SetValue(null,9999);
Check(Count()==256,"Native callback bypassed upper bound");
property.SetValue(null,-20);
Check(Count()==1,"Native callback bypassed lower bound");
property.SetValue(null,16);
Check(Count()==16,"Native restore-default failed");
// The native global reset must reset our hotkeys as one operation and must
// never alter this addon when some other mod restores its own defaults.
var entry=mod.GetType("SpireChoiceDelta.Entry",true)!;
entry.GetProperty("Sampling",StaticPrivate)!.SetValue(null,config);
configType.GetMethod("SetHotkey",Members)!.Invoke(config,new object[]{"toggle_hotkey","Ctrl+H"});
var displayMode=mod.GetType("SpireChoiceDelta.WinRateMode",true)!;
configType.GetMethod("SetDisplay",Members)!.Invoke(config,new object[]{Enum.Parse(displayMode,"AfterChoice"),true});
object nativeInstance=new();
bridge.GetField("_config",StaticPrivate)!.SetValue(null,nativeInstance);
var resetNative=bridge.GetMethod("RestoreDefaults",StaticPrivate)!;
resetNative.Invoke(null,new[]{new object()});
Check((string)configType.GetProperty("ToggleHotkey",Members)!.GetValue(config)! == "Ctrl+H",
    "Another mod's restore-default action changed our hotkeys");
Check(configType.GetProperty("DisplayMode",Members)!.GetValue(config)!.ToString()=="AfterChoice" &&
    (bool)configType.GetProperty("ShowCalculationMethod",Members)!.GetValue(config)!,
    "Another mod's restore-default action changed our win-rate display");
resetNative.Invoke(null,new[]{nativeInstance});
Check((string)configType.GetProperty("ToggleHotkey",Members)!.GetValue(config)! == "F3",
    "Our native restore-default action left the customized hotkeys active");
Check(configType.GetProperty("DisplayMode",Members)!.GetValue(config)!.ToString()=="Delta" &&
    !(bool)configType.GetProperty("ShowCalculationMethod",Members)!.GetValue(config)!,
    "Our native restore-default action left the custom win-rate display active");
Console.WriteLine($"PASS {checks}: absent/disabled/failed optional mod gating, installed BaseLib slider metadata, existing-value migration, shared JSON persistence, refresh revision, bounds and F11 coherence");
