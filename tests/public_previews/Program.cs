using System.Reflection;
using System.Runtime.Loader;
using System.Linq.Expressions;
using System.Text.Json.Nodes;
using System.Reflection.Emit;

// Exercise the production helper against installed game classes. Never starts
// the game, touches a run, obtains an item, or invokes any reward generator.
string game=Path.GetFullPath(args[0]);
string addon=Path.GetFullPath(args[1]);
string[] paths={Path.Combine(game,"data_sts2_windows_x86_64"),Path.Combine(game,"mods","SpireAdvisor"),Path.GetDirectoryName(addon)!};
AssemblyLoadContext.Default.Resolving+=(_,name)=>
{
    foreach(string directory in paths)
    {
        string path=Path.Combine(directory,name.Name+".dll");
        if(File.Exists(path)) return AssemblyLoadContext.Default.LoadFromAssemblyPath(path);
    }
    return null;
};
var sts=AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(paths[0],"sts2.dll"));
var mod=AssemblyLoadContext.Default.LoadFromAssemblyPath(addon);
// Dependency narrowing uses the actual callback override, not the game's UI
// HasUponPickupEffect flag (which is false for some active ancient pickups).
var relicBase=sts.GetType("MegaCrit.Sts2.Core.Models.RelicModel",true)!;
foreach(var (name,hasPickup) in new[]{("Anchor",false),("Mango",true),("SilkenTress",true),("ScrollBoxes",true)})
{
    var type=sts.GetType("MegaCrit.Sts2.Core.Models.Relics."+name,true)!;
    bool actual=type.GetMethod("AfterObtained",Type.EmptyTypes)?.DeclaringType!=relicBase;
    if(actual!=hasPickup)throw new Exception("Wrong real pickup callback classification: "+name);
}
Console.WriteLine("PASS: actual inherited no-op versus overridden pickup callbacks, including hidden animation flags");
var abstractType=sts.GetType("MegaCrit.Sts2.Core.Models.AbstractModel",true)!;
var mutable=abstractType.GetProperty("IsMutable")!;
var id=abstractType.GetProperty("Id")!;
// Minimal private test-process catalog for AfterCloned's canonical lookup.
var catalog=(System.Collections.IDictionary)sts.GetType("MegaCrit.Sts2.Core.Models.ModelDb",true)!.GetField("_contentById",BindingFlags.NonPublic|BindingFlags.Static)!.GetValue(null)!;
var clone=mod.GetType("SpireChoiceDelta.PublicPreviews",true)!.GetMethod("CloneRelic",BindingFlags.NonPublic|BindingFlags.Static)!;
foreach(string name in new[]{"CursedPearl","DollysMirror","TouchOfOrobas"})
{
    var type=sts.GetType("MegaCrit.Sts2.Core.Models.Relics."+name,true)!;
    var canonical=Activator.CreateInstance(type)!;
    catalog.Add(id.GetValue(canonical)!,canonical);
    if((bool)mutable.GetValue(canonical)!) throw new Exception("Expected canonical source: "+name);
    var first=clone.Invoke(null,new[]{canonical})!;
    var retained=type.GetField("_starterRelic",BindingFlags.NonPublic|BindingFlags.Instance);
    if(retained is not null) retained.SetValue(first,id.GetValue(canonical));
    var second=clone.Invoke(null,new[]{first})!;
    if(ReferenceEquals(canonical,first)||ReferenceEquals(first,second)||!(bool)mutable.GetValue(first)!||!(bool)mutable.GetValue(second)!||(bool)mutable.GetValue(canonical)!)
        throw new Exception("Preview clone aliased or mutated source: "+name);
    if(retained is not null && (!Equals(retained.GetValue(first),retained.GetValue(second)) || retained.GetValue(canonical) is not null))
        throw new Exception("Initialized ancient state was lost or canonical state mutated");
    Console.WriteLine("PASS: canonical and mutable detached clones: "+name);
}

// Wuppy's event uses a text HoverTip, not a relic instance. Each option must
// have its own initialized clone: 60/30 is ordinary data, never a default-ID
// catalog substitution. Do not invoke Obtain, AfterObtained or SummonPet.
var wuppyType=sts.GetType("MegaCrit.Sts2.Core.Models.Relics.Wuppy",true)!;
var wuppyCanonical=Activator.CreateInstance(wuppyType)!;
catalog[id.GetValue(wuppyCanonical)!]=wuppyCanonical;
var initializedWuppy=mod.GetType("SpireChoiceDelta.PublicPreviews",true)!.GetMethod("InitializedWuppy",BindingFlags.NonPublic|BindingFlags.Static)!;
var wuppyHpVariable=mod.GetType("SpireChoiceDelta.PublicPreviews",true)!.GetMethod("WuppyHpVariable",BindingFlags.NonPublic|BindingFlags.Static)!;
object? previousWuppy=null;
foreach(int hp in new[]{60,30,74,41})
{
    var preview=initializedWuppy.Invoke(null,new object[]{hp})!;
    if(ReferenceEquals(preview,wuppyCanonical)||ReferenceEquals(preview,previousWuppy)||!(bool)mutable.GetValue(preview)!)
        throw new Exception("Wuppy initialized preview aliases source/other option");
    foreach(string prop in new[]{"CurrentHp","MaxHp","DisplayAmount"})
        if((int)wuppyType.GetProperty(prop)!.GetValue(preview)! != hp)throw new Exception("Wrong Wuppy initialized "+prop);
    if(wuppyType.GetProperty("Status")!.GetValue(preview)!.ToString()!="Normal")throw new Exception("New Wuppy must be active");
    var wuppyVariables=wuppyType.GetProperty("DynamicVars")!.GetValue(preview)!;
    foreach(string varName in new[]{"CurrentHp","MaxHp"})
    {
        var dynamicVar=wuppyVariables.GetType().GetProperty("Item")!.GetValue(wuppyVariables,new object[]{varName})!;
        if((int)dynamicVar.GetType().GetProperty("IntValue")!.GetValue(dynamicVar)! != hp)throw new Exception("Wrong Wuppy model variable "+varName);
    }
    previousWuppy=preview;
}
if((int)wuppyType.GetProperty("MaxHp")!.GetValue(wuppyCanonical)! != 0||(bool)mutable.GetValue(wuppyCanonical)!)
    throw new Exception("Wuppy canonical state was mutated");
foreach(var (key,expected) in new[]{("HELP_IMMEDIATELY","ImmediateWuppyHp"),("BE_CAUTIOUS","CautiousWuppyHp"),("IGNORE",(string?)null)})
    if(!Equals(wuppyHpVariable.Invoke(null,new object[]{"WUPPY_IN_TROUBLE.pages.INITIAL.options."+key}),expected))
        throw new Exception("Wrong Wuppy option HP variable");
Console.WriteLine("PASS: actual Wuppy per-option clones, custom HP, model variables/counter/status and canonical immutability");

// Real enchantment classes, but no texture/hover-tip loading. The relevant
// game HoverTip carries text/icon only; empty Models must still resolve a
// verified event's enchantment rather than silently losing its parent preview.
var eventRules=new[]
{
    ("SELF_HELP_BOOK.pages.INITIAL.options.READ_THE_BACK","Sharp"),
    ("SELF_HELP_BOOK.pages.INITIAL.options.READ_PASSAGE","Nimble"),
    ("SELF_HELP_BOOK.pages.INITIAL.options.READ_ENTIRE_BOOK","Swift"),
    ("FIELD_OF_MAN_SIZED_HOLES.pages.INITIAL.options.ENTER_YOUR_HOLE","PerfectFit"),
    ("GRAVE_OF_THE_FORGOTTEN.pages.INITIAL.options.CONFRONT","SoulsPower"),
    ("SAPPHIRE_SEED.pages.INITIAL.options.PLANT","Sown"),
    ("SPIRALING_WHIRLPOOL.pages.INITIAL.options.OBSERVE","Spiral"),
    ("STONE_OF_ALL_TIME.pages.INITIAL.options.PUSH","Vigorous"),
    ("SYMBIOTE.pages.INITIAL.options.APPROACH","Corrupted"),
    ("WATERLOGGED_SCRIPTORIUM.pages.INITIAL.options.PRICKLY_SPONGE","Steady"),
    ("WATERLOGGED_SCRIPTORIUM.pages.INITIAL.options.TENTACLE_QUILL","Steady"),
    ("WOOD_CARVINGS.pages.INITIAL.options.SNAKE","Slither")
};
var enchantments=new Dictionary<string,object>();
foreach(string name in eventRules.Select(r=>r.Item2).Distinct())
{
    object canonical=Activator.CreateInstance(sts.GetType("MegaCrit.Sts2.Core.Models.Enchantments."+name,true)!)!;
    catalog.Add(id.GetValue(canonical)!,canonical);enchantments.Add(name,canonical);
}
// Restrict the isolated test catalog's debug enumeration to registered types;
// this fixture affects only this test process, never the running game.
sts.GetType("MegaCrit.Sts2.Core.Models.ModelDb",true)!.GetField("_allAbstractModelSubtypes",BindingFlags.NonPublic|BindingFlags.Static)!
    .SetValue(null,enchantments.Values.Select(v=>v.GetType()).ToArray());
var resolve=mod.GetType("SpireChoiceDelta.FollowupPreviews",true)!.GetMethod("ResolveEventEnchantment",BindingFlags.NonPublic|BindingFlags.Static)!;
var noTips=Array.CreateInstance(abstractType,0);
foreach(var (key,name) in eventRules)
    if(!ReferenceEquals(resolve.Invoke(null,new object[]{key,noTips}),enchantments[name]))
        throw new Exception("Missing/wrong event enchantment without model hover tip: "+key);
if(resolve.Invoke(null,new object[]{"UNKNOWN_EVENT.options.ENCHANT",noTips}) is not null)
    throw new Exception("Unknown event must not guess its enchantment");
object existing=enchantments["Spiral"].GetType().GetMethod("ToMutable")!.Invoke(enchantments["Spiral"],null)!;
var tips=Array.CreateInstance(abstractType,1);tips.SetValue(existing,0);
if(!ReferenceEquals(resolve.Invoke(null,new object[]{eventRules[6].Item1,tips}),existing))
    throw new Exception("An actual enchantment hover model must retain precedence");
Console.WriteLine("PASS: 12 event enchantment entrances without model hover tips, unknown-event rejection and actual-model precedence");

// Potion Courier's fixed rewards must honor the live procurement gate (Sozu
// included), while inspecting only a detached copy of the public tooltip.
object Register(string fullName)
{
    object canonical=Activator.CreateInstance(sts.GetType(fullName,true)!)!;
    catalog.Add(id.GetValue(canonical)!,canonical);return canonical;
}
object courier=Register("MegaCrit.Sts2.Core.Models.Events.PotionCourier");
courier=courier.GetType().GetMethod("ToMutable")!.Invoke(courier,null)!;
object foul=Register("MegaCrit.Sts2.Core.Models.Potions.FoulPotion");
var advisor=AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(paths[1],"SpireAdvisor.dll"));
Type contextType=advisor.GetType("SpireHost.Driver.EventContext",true)!;
Type optionType=advisor.GetType("SpireHost.Driver.EventOptionInfo",true)!;
object context=Activator.CreateInstance(contextType)!;
contextType.GetField("Event")!.SetValue(context,courier);
object option=Activator.CreateInstance(optionType)!;
optionType.GetField("Index")!.SetValue(option,7);
optionType.GetField("TextKey")!.SetValue(option,"POTION_COURIER.pages.INITIAL.options.GRAB_POTIONS");
var optionModels=(System.Collections.IList)optionType.GetField("Models")!.GetValue(option)!;
optionModels.Add(foul);
((System.Collections.IList)contextType.GetField("Options")!.GetValue(context)!).Add(option);
MethodInfo courierInfo=mod.GetType("SpireChoiceDelta.PublicPreviews",true)!.GetMethod("PotionCourierInfo",BindingFlags.NonPublic|BindingFlags.Static)!;
Type potionType=sts.GetType("MegaCrit.Sts2.Core.Models.PotionModel",true)!;
int calls=0;bool allow=true;
Func<object,bool> observe=potion=>
{
    calls++;
    if(ReferenceEquals(potion,optionModels[0]) || !(bool)mutable.GetValue(potion)!)
        throw new Exception("Procurement gate must receive a detached mutable public potion");
    return allow;
};
var parameter=Expression.Parameter(potionType);
var callback=Expression.Lambda(typeof(Func<,>).MakeGenericType(potionType,typeof(bool)),
    Expression.Invoke(Expression.Constant(observe),Expression.Convert(parameter,typeof(object))),parameter).Compile();
JsonObject? ReadCourier()=>(JsonObject?)courierInfo.Invoke(null,new[]{context,(object)callback});
var courierData=ReadCourier()!;
if(courierData["option_index"]!.GetValue<int>()!=7 || courierData["potion"]!.GetValue<string>()!="FOUL_POTION" ||
    courierData["count"]!.GetValue<int>()!=3 || !courierData["can_procure"]!.GetValue<bool>() || (bool)mutable.GetValue(foul)!)
    throw new Exception("Wrong public Potion Courier reward identity/count/permission or mutated canonical");
allow=false;optionModels[0]=potionType.GetMethod("ToMutable")!.Invoke(foul,null)!;
if(ReadCourier()!["can_procure"]!.GetValue<bool>()) throw new Exception("Denied procurement was lost");
// Use a changed live variable to catch accidental hard-coding of the base 3.
object vars=courier.GetType().GetProperty("DynamicVars")!.GetValue(courier)!;
object countVar=vars.GetType().GetProperty("Item")!.GetValue(vars,new object[]{"FoulPotions"})!;
countVar.GetType().GetField("_baseValue",BindingFlags.NonPublic|BindingFlags.Instance)!.SetValue(countVar,2m);
if(ReadCourier()!["count"]!.GetValue<int>()!=2) throw new Exception("Live reward count was not preserved");
int beforeCalls=calls;
optionModels.Clear();
if(ReadCourier() is not null || calls!=beforeCalls) throw new Exception("Missing public potion identity must not invoke the gate");
optionModels.Add(foul);optionModels.Add(foul);
if(ReadCourier() is not null || calls!=beforeCalls) throw new Exception("Ambiguous potion identities must fail closed");
optionModels.RemoveAt(1);
optionType.GetField("TextKey")!.SetValue(option,"POTION_COURIER.pages.INITIAL.options.RANSACK");
if(ReadCourier() is not null || calls!=beforeCalls) throw new Exception("Other Courier options are not fixed potion rewards");
Console.WriteLine("PASS: Potion Courier public identity/live count, allowed and denied gates, canonical/mutable detached tips, missing/ambiguous/other-option rejection");

// Verify advertised rarity masses against the current game's real IL. Do not
// invoke its generator even in a test: that would require and consume RNG.
var factory=sts.GetType("MegaCrit.Sts2.Core.Factories.PotionFactory",true)!;
var generate=factory.GetMethod("CreateRandomPotions",BindingFlags.NonPublic|BindingFlags.Public|BindingFlags.Static)!;
var il=generate.GetMethodBody()!.GetILAsByteArray()!;
var opcodes=typeof(OpCodes).GetFields(BindingFlags.Public|BindingFlags.Static)
    .Where(f=>f.FieldType==typeof(OpCode)).Select(f=>(OpCode)f.GetValue(null)!).ToDictionary(o=>unchecked((ushort)o.Value));
List<float> singles=new();
for(int at=0;at<il.Length;)
{
    ushort value=il[at++];if(value==0xfe)value=(ushort)(0xfe00|il[at++]);
    var code=opcodes[value];
    if(code==OpCodes.Ldc_R4)singles.Add(BitConverter.ToSingle(il,at));
    at+=code.OperandType switch
    {
        OperandType.InlineNone=>0,
        OperandType.ShortInlineBrTarget or OperandType.ShortInlineI or OperandType.ShortInlineVar=>1,
        OperandType.InlineVar=>2,
        OperandType.InlineI8 or OperandType.InlineR=>8,
        OperandType.InlineSwitch=>4+4*BitConverter.ToInt32(il,at),
        _=>4
    };
}
var thresholds=singles.Where(x=>x>0&&x<1).Distinct().Order().ToArray();
if(thresholds.Length!=2)throw new Exception("Potion rarity threshold structure changed");
var potionPreviews=mod.GetType("SpireChoiceDelta.PotionPreviews",true)!;
var odds=(JsonObject)potionPreviews.GetMethod("Odds",BindingFlags.NonPublic|BindingFlags.Static)!.Invoke(null,null)!;
foreach(var (key,expected) in new[]{("Rare",(double)thresholds[0]),("Uncommon",(double)(thresholds[1]-thresholds[0])),("Common",1.0-thresholds[1])})
    if(Math.Abs(odds[key]!.GetValue<double>()-expected)>1e-7)throw new Exception("Potion weights differ from real game's thresholds: "+key);

object amber=Register("MegaCrit.Sts2.Core.Models.Potions.Ambergris");
var permissionInputs=Array.CreateInstance(potionType,3);
permissionInputs.SetValue(foul,0);permissionInputs.SetValue(amber,1);permissionInputs.SetValue(foul,2);
int permissionCalls=0;
Func<object,bool> checkPermission=potion=>
{
    permissionCalls++;
    if(ReferenceEquals(potion,foul)||ReferenceEquals(potion,amber)||!(bool)mutable.GetValue(potion)!)
        throw new Exception("Random candidate permission leaked original/canonical instance");
    return !Equals(id.GetValue(potion),id.GetValue(foul));
};
var permissionCallback=Expression.Lambda(typeof(Func<,>).MakeGenericType(potionType,typeof(bool)),
    Expression.Invoke(Expression.Constant(checkPermission),Expression.Convert(parameter,typeof(object))),parameter).Compile();
var permissions=(JsonObject)potionPreviews.GetMethod("Permissions",BindingFlags.NonPublic|BindingFlags.Static)!
    .Invoke(null,new object[]{permissionInputs,permissionCallback})!;
if(permissions.Count!=2||permissionCalls!=2||permissions["FOUL_POTION"]!.GetValue<bool>()||!permissions["AMBERGRIS"]!.GetValue<bool>()||
    (bool)mutable.GetValue(foul)!||(bool)mutable.GetValue(amber)!)
    throw new Exception("Random potion permission lost a denied candidate, duplicated calls, or changed source");
Console.WriteLine("PASS: random potion rarity weights match actual game IL; denied candidates retained, duplicate types coalesced, detached permission checks");

// Use the installed game's actual public option IDs, not a fixture spelling.
string RealOptionId(string name)
{
    Type type=sts.GetType("MegaCrit.Sts2.Core.Entities.RestSite."+name+"RestSiteOption",true)!;
    object instance=System.Runtime.CompilerServices.RuntimeHelpers.GetUninitializedObject(type);
    return (string)type.GetProperty("OptionId")!.GetValue(instance)!;
}
var needsRest=potionPreviews.GetMethod("NeededAtRest",BindingFlags.NonPublic|BindingFlags.Static)!;
bool NeedsRest(string option,bool mailbox)=>(bool)needsRest.Invoke(null,new object[]{new HashSet<string>{option},mailbox})!;
string heal=RealOptionId("Heal"),dig=RealOptionId("Dig"),smith=RealOptionId("Smith");
if(!NeedsRest(heal,true)||NeedsRest(heal,false)||!NeedsRest(dig,false)||NeedsRest(smith,true))
    throw new Exception("Potion templates not routed from actual Rest option IDs");
Console.WriteLine("PASS: actual Heal/Dig/Smith option IDs request potion metadata only for relevant rest choices");
