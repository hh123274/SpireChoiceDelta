using System.Collections;
using System.Reflection;
using System.Runtime.Loader;

string game=Path.GetFullPath(args[0]),addon=Path.GetFullPath(args[1]);
string[] paths={Path.Combine(game,"data_sts2_windows_x86_64"),Path.Combine(game,"mods","SpireAdvisor"),Path.GetDirectoryName(addon)!};
AssemblyLoadContext.Default.Resolving+=(_,name)=>
{
    foreach(var directory in paths)
    {
        var path=Path.Combine(directory,name.Name+".dll");
        if(File.Exists(path))return AssemblyLoadContext.Default.LoadFromAssemblyPath(path);
    }
    return null;
};
var mod=AssemblyLoadContext.Default.LoadFromAssemblyPath(addon);
var copy=mod.GetType("SpireChoiceDelta.DecisionSnapshots",true)!.GetMethod("Copy",BindingFlags.NonPublic|BindingFlags.Static)!;
var decisionType=copy.GetParameters()[0].ParameterType;
var host=decisionType.Assembly;
object Make(string name)=>Activator.CreateInstance(host.GetType("SpireHost.Driver."+name,true)!)!;
void Set(object obj,string field,object? value)=>obj.GetType().GetField(field)!.SetValue(obj,value);
object? Get(object obj,string field)=>obj.GetType().GetField(field)!.GetValue(obj);
IList List(object obj,string field)=>(IList)Get(obj,field)!;
int checks=0;
void Check(bool value,string note) { if(!value)throw new Exception(note);checks++; }
object Freeze(object context)
{
    var source=Make("Decision");Set(source,"Context",context);
    var action=Make("LegalAction");Set(action,"Seat",1);List(source,"Actions").Add(action);
    var result=copy.Invoke(null,new[]{source})!;
    List(source,"Actions").Clear();
    Check(List(result,"Actions").Count==1,"actions list reused scanner storage");
    Check(!ReferenceEquals(Get(source,"Context"),Get(result,"Context")),"context object reused scanner storage");
    return Get(result,"Context")!;
}
var card=Make("CardSelectContext");
Set(card,"OptionCounts",new[]{2,3});Set(card,"OptionPicked",new[]{1,0});Set(card,"PromptKey","first");
List(card,"PickedOrdinals").Add(0);List(card,"Picked").Add(null);
var frozenCard=Freeze(card);
((int[])Get(card,"OptionCounts")!)[0]=9;((int[])Get(card,"OptionPicked")!)[0]=9;
List(card,"PickedOrdinals").Clear();List(card,"Picked").Clear();Set(card,"PromptKey","changed");
Check(((IReadOnlyList<int>)Get(frozenCard,"OptionCounts")!)[0]==2,"option counts changed after capture");
Check(((int[])Get(frozenCard,"OptionPicked")!)[0]==1,"selection counts changed after capture");
Check(List(frozenCard,"PickedOrdinals").Count==1&&List(frozenCard,"Picked").Count==1,"picked lists changed after capture");
Check((string)Get(frozenCard,"PromptKey")! =="first","prompt changed after capture");
var events=Make("EventContext");var option=Make("EventOptionInfo");
Set(events,"EventId","TEST");Set(option,"TextKey","FIRST");Set(option,"Legal",true);
List(option,"Vars").Add(new KeyValuePair<string,int>("Cost",10));List(option,"Cards").Add(null);List(option,"Models").Add(null);
List(events,"Options").Add(option);List(events,"PageVars").Add(new KeyValuePair<string,int>("Hp",3));List(events,"SeatVotes").Add(1);
var frozenEvent=Freeze(events);var frozenOption=List(frozenEvent,"Options")[0]!;
Set(option,"TextKey","SECOND");Set(option,"Legal",false);List(option,"Vars").Clear();List(option,"Cards").Clear();List(option,"Models").Clear();
List(events,"Options").Clear();List(events,"PageVars").Clear();List(events,"SeatVotes").Clear();
Check((string)Get(frozenOption,"TextKey")! =="FIRST"&&(bool)Get(frozenOption,"Legal")!,"reused EventOptionInfo changed captured option");
Check(List(frozenOption,"Vars").Count==1&&List(frozenOption,"Cards").Count==1&&List(frozenOption,"Models").Count==1,"event model/variable lists aliased");
Check(List(frozenEvent,"Options").Count==1&&List(frozenEvent,"PageVars").Count==1&&List(frozenEvent,"SeatVotes").Count==1,"event context lists aliased");
foreach(string context in new[]{"ShopContext","RestContext","RewardContext","CardRewardContext","TreasureContext","MapContext"})Freeze(Make(context));
Console.WriteLine($"PASS decision snapshots: {checks} assertions; scanner mutation cannot rewrite captured lists.");
