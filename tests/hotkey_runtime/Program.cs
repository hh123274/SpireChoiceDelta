using System.Reflection;
using System.Reflection.Emit;
using System.Runtime.CompilerServices;
using System.Runtime.Loader;
using Godot;
using HarmonyLib;
using SpireAdvisor.Advisor;
using SpireChoiceDelta;

string game = args.Length > 0 ? Path.GetFullPath(args[0]) : @"C:\software\Steam\steamapps\common\Slay the Spire 2";
AssemblyLoadContext.Default.Resolving += (_, name) => {
    foreach (string directory in new[]{Path.Combine(game,"data_sts2_windows_x86_64"),Path.Combine(game,"mods","SpireAdvisor")})
    {
        string path=Path.Combine(directory,name.Name+".dll");
        if(File.Exists(path))return AssemblyLoadContext.Default.LoadFromAssemblyPath(path);
    }
    return null;
};
Checks.Run();

static class Checks
{
    [MethodImpl(MethodImplOptions.NoInlining)]
    internal static void Run()
    {
        int checks=0;
        void Check(bool value,string note) { if(!value)throw new Exception(note);checks++; }
        var state=new HotkeyInputState();var keys=new HashSet<Key>();long revision=0;
        HotkeyInputState.Sample Read(bool edit=false,string toggle="F3",string details="Shift+F3",string settings="F11")
            =>state.Read(toggle,details,settings,revision,keys.Contains,edit);
        Check(!Read().Toggle,"Idle input triggered");
        keys.UnionWith(new[]{Key.F3,Key.Shift});var sample=Read();
        Check(sample.Details && !sample.Toggle,"Shift+F3 must only toggle details");
        Check(!Read().Details,"Held details key repeated");
        keys.Remove(Key.Shift);sample=Read();
        Check(!sample.Toggle && !sample.Details,"Releasing modifier fired plain F3");
        keys.Clear();Read();keys.Add(Key.F3);
        Check(Read().Toggle && !Read().Toggle,"F3 did not produce exactly one toggle");
        keys.Clear();Read();keys.Add(Key.F3);
        Check(!Read(edit:true).Toggle,"Typing triggered overlay hotkey");
        Check(!Read().Toggle,"Leaving edit focus with key held triggered hotkey");
        keys.Clear();Read();keys.Add(Key.F3);
        Check(Read().Toggle,"Released/repressed hotkey remained blocked after editing");
        keys.Clear();Read();keys.Add(Key.F6);revision++;
        Check(!Read(toggle:"F6").Toggle,"Rebinding to held key triggered action");
        keys.Clear();Read(toggle:"F6");keys.Add(Key.F6);
        Check(Read(toggle:"F6").Toggle,"New binding did not become live after release");
        keys.Clear();Read(toggle:"F6");keys.Add(Key.F3);
        Check(!Read(toggle:"F6").Toggle,"Old binding still toggles overlay");
        keys.Clear();Read(toggle:"F6");keys.Add(Key.F11);
        Check(Read(toggle:"F6").SettingsDown && Read(toggle:"F6").SettingsDown,"Settings must retain press state for original edge handling");
        Check(!Read(edit:true,toggle:"F6").SettingsDown,"Settings must not toggle while editing");
        Check(!Read(toggle:"F6").SettingsDown,"Leaving edit focus retriggered held settings key");
        keys.Clear();Read(toggle:"F6");revision++;Read(toggle:"F6",settings:"Ctrl+F10");
        keys.Add(Key.F10);Check(!Read(toggle:"F6",settings:"Ctrl+F10").SettingsDown,"Missing modifier matched settings");
        keys.Clear();Read(toggle:"F6",settings:"Ctrl+F10");keys.UnionWith(new[]{Key.F10,Key.Ctrl});
        sample=Read(toggle:"F6",settings:"Ctrl+F10");
        Check(sample.SettingsDown && sample.Claims(Key.F10) && !sample.Claims(Key.F8),"Matched custom settings key must suppress conflicting AI action only");
        keys.Remove(Key.Ctrl);sample=Read(toggle:"F6",settings:"Ctrl+F10");
        Check(sample.Claims(Key.F10) && !state.AdvisorPressed(Key.F10,true,false),
            "Releasing Ctrl while holding F10 must not enable original autoplay");
        keys.Clear();sample=Read(toggle:"F6",settings:"Ctrl+F10");
        Check(!sample.Claims(Key.F10),"Released custom key claim was retained");
        keys.Add(Key.F10);Read(toggle:"F6",settings:"Ctrl+F10");
        Check(state.AdvisorPressed(Key.F10,true,false),"A fresh plain F10 press must reach original AI again");
        keys.Clear();Read(toggle:"F6",settings:"Ctrl+F10");keys.UnionWith(new[]{Key.F10,Key.Ctrl});
        Read(toggle:"F6",settings:"Ctrl+F10");revision++;
        sample=Read(toggle:"F6",settings:"Ctrl+F9");
        Check(sample.Claims(Key.F10) && !state.AdvisorPressed(Key.F10,true,false),
            "Rebinding while old main key remains held released its claim");
        keys.Remove(Key.Ctrl);Read(toggle:"F6",settings:"Ctrl+F9");
        Check(!state.AdvisorPressed(Key.F10,true,false),"Rebinding then releasing modifier leaked held old key");
        keys.Clear();Read(toggle:"F6",settings:"Ctrl+F9");keys.Add(Key.F10);Read(toggle:"F6",settings:"Ctrl+F9");
        Check(state.AdvisorPressed(Key.F10,true,false),"Rebinding permanently suppressed released old key");
        keys.Clear();Read(toggle:"F6",settings:"Ctrl+F9");keys.Add(Key.F8);Read(edit:true,toggle:"F6",settings:"Ctrl+F9");
        Check(!state.AdvisorPressed(Key.F8,true,true),"Typing did not suppress original AI input");
        Read(toggle:"F6",settings:"Ctrl+F9");
        Check(!state.AdvisorPressed(Key.F8,true,false),"Ending editing with key held triggered original AI");
        keys.Clear();Read(toggle:"F6",settings:"Ctrl+F9");keys.Add(Key.F8);Read(toggle:"F6",settings:"Ctrl+F9");
        Check(state.AdvisorPressed(Key.F8,true,false),"Original AI input did not recover after release/repress");
        keys.Clear();revision++;Read(toggle:"F6",settings:"Ctrl+F10");
        keys.Clear();Read(toggle:"F6",settings:"Ctrl+F10");keys.UnionWith(new[]{Key.F10,Key.Ctrl,Key.Shift});
        Check(!Read(toggle:"F6",settings:"Ctrl+F10").SettingsDown,"Extra modifier incorrectly matched settings");
        keys.Clear();revision++;Read(toggle:"None",details:"None",settings:"None");keys.UnionWith(new[]{Key.F3,Key.F11});
        sample=Read(toggle:"None",details:"None",settings:"None");
        Check(!sample.Toggle && !sample.Details && !sample.SettingsDown && !sample.Claims(Key.F3),"Disabled keys still active");

        // Read the current installed advisor's actual IL; transformation must
        // replace exactly its six key checks, retaining all original control
        // flow, edge state and the single SettingsPanel.Toggle call.
        var method=AccessTools.Method(typeof(AdvisorLoop),"Keys");
        var before=PatchProcessor.GetOriginalInstructions(method).ToList();
        var after=HotkeyRuntime.ReplaceAdvisorChecks(before).ToList();
        var changed=before.Zip(after).Where(p=>!Equals(p.First.operand,p.Second.operand)).ToArray();
        Check(before.Count==after.Count && changed.Length==6,"Wrong number of input-check replacements");
        Check(changed.All(p=>p.First.opcode==OpCodes.Call && p.Second.opcode==OpCodes.Call),"Transpiler changed non-call control flow");
        Check(changed.Count(p=>((MethodInfo)p.Second.operand).Name=="SettingsPressed")==1,"Settings input replaced more than once");
        Check(changed.Count(p=>((MethodInfo)p.Second.operand).Name=="AdvisorPressed")==5,"Other AI key checks not isolated");
        Check(after.Count(i=>i.operand is MethodInfo m&&m.Name=="Toggle"&&m.DeclaringType?.FullName=="SpireAdvisor.Ui.SettingsPanel")==1,
            "Settings toggle path duplicated or removed");
        Check(before.Zip(after).All(p=>p.First.labels.SequenceEqual(p.Second.labels)&&p.First.blocks.SequenceEqual(p.Second.blocks)),
            "Transpiler changed labels or exception boundaries");
        bool rejected=false;
        try { HotkeyRuntime.ReplaceAdvisorChecks(before.Where(i=>i.operand is not FieldInfo f||f.Name!="_settingsKey")).ToArray(); }
        catch(InvalidOperationException) { rejected=true; }
        Check(rejected,"Incompatible advisor IL must not install partial rewrite");
        var harmony=new Harmony("SpireChoiceDelta.Tests.HotkeyRuntime");
        try
        {
            HotkeyRuntime.Install(harmony);
            Check(Harmony.GetPatchInfo(method)?.Transpilers.Any(p=>p.owner==harmony.Id)==true,
                "Actual advisor method did not accept the hotkey transpiler");
        }
        finally { harmony.Unpatch(method,HarmonyPatchType.All,harmony.Id); }
        Console.WriteLine($"PASS {checks}: hotkey input edges, modifiers, editing/rebinding suppression, conflicts and installed advisor IL rewrite");
    }
}

namespace SpireChoiceDelta
{
    internal static class Entry { internal static SamplingConfig Sampling { get; set; }=null!; }
}
