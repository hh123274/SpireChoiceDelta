using System.Runtime.CompilerServices;
using System.Text.Json.Nodes;
using SpireChoiceDelta;

int checks=0,scenarios=0;
void Assert(bool condition,string message) { if(!condition)throw new Exception(message);checks++; }
void Test(string name,Action run) { run();scenarios++;Console.WriteLine("PASS "+name); }
JsonObject Number(int index,double delta,bool hidden=false) => new() {
    ["index"]=index,["pwin"]=.5+delta/100,["delta_pp"]=delta,["hidden"]=hidden,
    ["details"]=new JsonObject { ["label"]="original" }
};
JsonObject Result(params JsonObject[] rows) => new() { ["rows"]=new JsonArray(rows.Cast<JsonNode?>().ToArray()) };
double Delta(PreviewDisplayState state,int index) => state.Rows[index]["delta_pp"]!.GetValue<double>();
object[] Keys(params string[] keys) => keys.Cast<object>().ToArray();

Test("first request is pending and completion uses explicit indices",()=>{
    var state=new PreviewDisplayState();
    Assert(!state.Begin("shop",Keys("a","b","c")),"first begin reused a value");
    Assert(state.Pending && state.Rows.Count==0,"first request must have no invented rows");
    state.Complete(Result(Number(2,3),Number(0,1),Number(1,2)));
    Assert(!state.Pending && state.Rows.Count==3,"completion did not finish the batch");
    Assert(Delta(state,0)==1 && Delta(state,1)==2 && Delta(state,2)==3,"array order was mistaken for action index");
});

Test("same shop refresh preserves numbers while new items remain pending",()=>{
    var state=new PreviewDisplayState();state.Begin("shop",Keys("a","b","c"));
    state.Complete(Result(Number(0,1),Number(1,-2),Number(2,3)));
    Assert(state.Begin("shop",Keys("c","new","a")),"refresh lost the successful snapshot");
    Assert(state.Pending && state.Rows.Count==2 && !state.Rows.ContainsKey(1),"new item reused a deleted item's value");
    Assert(Delta(state,0)==3 && Delta(state,2)==1,"reordered items have wrong values");
    Assert(state.Rows[0]["index"]!.GetValue<int>()==0 && state.Rows[2]["index"]!.GetValue<int>()==2,"retained row index not rewritten");
    state.Complete(Result(Number(2,8),Number(1,9)));
    Assert(state.Rows.Count==2 && !state.Rows.ContainsKey(0),"completion retained an absent old row");
    Assert(state.Begin("shop",Keys("c","new","a")) && !state.Rows.ContainsKey(0),"absent completed row persisted in cache");
});

Test("different shop or run scope clears old values",()=>{
    var run=new object();var shop=new object();var state=new PreviewDisplayState();
    object Scope(object r,object s)=>(new ReferenceIdentity(r),new ReferenceIdentity(s));
    state.Begin(Scope(run,shop),Keys("a"));state.Complete(Result(Number(0,4)));
    Assert(state.Begin(Scope(run,shop),Keys("a")),"equivalent tuple scope did not match");
    Assert(!state.Begin(Scope(run,new object()),Keys("a")) && state.Rows.Count==0,"different shop reused old values");
    state.Complete(Result(Number(0,6)));
    Assert(!state.Begin(Scope(new object(),shop),Keys("a")) && state.Rows.Count==0,"new run reused old values");
    Assert(!state.Begin(Scope(run,shop),Keys("a")),"a prior scope survived replacement by a new shop");
});

Test("nonshop pages do not inherit shop values and returning can refresh",()=>{
    var state=new PreviewDisplayState();state.Begin("shop",Keys("a"));state.Complete(Result(Number(0,2)));
    Assert(!state.Begin(null,Keys("a")) && state.Rows.Count==0,"card selection inherited shop value");
    state.Complete(Result(Number(0,90)));
    Assert(!state.Begin(null,Keys("a")) && state.Rows.Count==0,"nonshop refresh inherited an old nonshop value");
    Assert(state.Begin("shop",Keys("a")) && Delta(state,0)==2,"nonshop result overwrote remembered shop snapshot");
});

Test("failed refresh keeps numeric shop rows and fills only missing actions",()=>{
    var state=new PreviewDisplayState();state.Begin("shop",Keys("a"));state.Complete(Result(Number(0,5)));
    state.Begin("shop",Keys("new","a"));state.Fail(2,"worker unavailable");
    Assert(!state.Pending && Delta(state,1)==5,"failure erased the known shop value");
    Assert(state.Rows[0]["note"]!.GetValue<string>()=="worker unavailable" && state.Rows[0]["delta_pp"] is null,"error placeholder invented a number");
    Assert(state.Begin("shop",Keys("a","new")) && Delta(state,0)==5 && !state.Rows.ContainsKey(1),"retry cached a failure placeholder");
    state.Complete(Result(Number(0,7),Number(1,8)));
    Assert(Delta(state,0)==7 && Delta(state,1)==8 && !state.Pending,"retry did not replace retained values");
});

Test("first-shop and nonshop failures never invent numeric results",()=>{
    var state=new PreviewDisplayState();state.Begin("shop",Keys("a"));state.Fail(1,"timeout");
    Assert(!state.Pending && state.Rows[0]["delta_pp"] is null,"first failure invented a value");
    Assert(!state.Begin("shop",Keys("a")),"failure was cached as a numeric result");
    state.Complete(Result(Number(0,5)));state.Begin(null,Keys("a","b"));state.Fail(2,"timeout");
    Assert(state.Rows.Count==2 && state.Rows.Values.All(r=>r["delta_pp"] is null),"nonshop failure leaked shop value");
    Assert(state.Begin("shop",Keys("a")) && Delta(state,0)==5,"nonshop failure erased last shop snapshot");
});

Test("hidden unsupported and nonnumeric rows never become retained numbers",()=>{
    var state=new PreviewDisplayState();var keys=Keys("visible","hidden","unsupported","string","nan","int");
    state.Begin("shop",keys);
    state.Complete(Result(Number(0,1),Number(1,2,true),new JsonObject { ["index"]=2,["note"]="unsupported" },
        new JsonObject { ["index"]=3,["delta_pp"]="3" },Number(4,double.NaN),new JsonObject { ["index"]=5,["delta_pp"]=4 }));
    Assert(state.Rows.Count==6 && state.Rows[1]["hidden"]!.GetValue<bool>(),"completed result dropped hidden or unsupported rows");
    Assert(state.Begin("shop",keys) && state.Rows.Count==2 && state.Rows.ContainsKey(0) && state.Rows.ContainsKey(5),"invalid or hidden row was cached");
    state.Complete(Result(new JsonObject { ["index"]=0,["note"]="now unsupported" }));
    Assert(!state.Begin("shop",keys),"unsupported completion resurrected an older numeric value");
});

Test("begin copies action keys and rows are detached from result and cache",()=>{
    var state=new PreviewDisplayState();object[] keys=Keys("a","b");state.Begin("shop",keys);
    keys[0]="changed";
    var result=Result(Number(0,1),Number(1,2));string original=result.ToJsonString();state.Complete(result);
    state.Rows[0]["details"]!["label"]="display mutation";
    Assert(result.ToJsonString()==original,"display state mutated caller's result JSON");
    ((JsonObject)result["rows"]![0]!)["delta_pp"]=40;
    Assert(Delta(state,0)==1,"caller result mutation changed displayed rows");
    Assert(state.Begin("shop",Keys("b","a")) && Delta(state,1)==1,"mutable input key array changed captured action identity");
    Assert(state.Rows[1]["details"]!["label"]!.GetValue<string>()=="original","display mutation changed cached row");
    state.Rows[1]["delta_pp"]=80;
    state.Begin("shop",Keys("a"));Assert(Delta(state,0)==1,"retained row shared storage with cache");
});

Test("complete ignores invalid indices instead of attaching them to another action",()=>{
    var state=new PreviewDisplayState();state.Begin("shop",Keys("a","b"));
    state.Complete(Result(Number(1,2),Number(-1,10),Number(5,20),new JsonObject { ["delta_pp"]=9 }));
    Assert(state.Rows.Count==1 && Delta(state,1)==2,"invalid index was interpreted as array position");
});

Test("reference identity separates value-equal objects in tuple keys",()=>{
    var first=new ValueEqual(1);var second=new ValueEqual(1);
    Assert(first.Equals(second),"test objects must compare equal by their own implementation");
    var a=new ReferenceIdentity(first);var b=new ReferenceIdentity(second);
    Assert(a.Equals(new ReferenceIdentity(first)) && !a.Equals(b),"identity wrapper used overridden Equals");
    Assert(a.GetHashCode()==RuntimeHelpers.GetHashCode(first),"identity hash is not runtime identity");
    Assert(new ReferenceIdentity(null).Equals(default(ReferenceIdentity)) && new ReferenceIdentity(null).GetHashCode()==0,"null reference identity is inconsistent");
    var state=new PreviewDisplayState();object Scope(object value)=>new ReferenceIdentity(value);
    object Action(object value)=>("buy",new ReferenceIdentity(value));
    state.Begin(Scope(first),new[]{Action(first)});state.Complete(Result(Number(0,3)));
    Assert(!state.Begin(Scope(first),new[]{Action(second)}),"value-equal item received another instance's number");
    Assert(state.Begin(Scope(first),new[]{Action(first)}) && Delta(state,0)==3,"same item identity did not retain its number");
    Assert(!state.Begin(Scope(second),new[]{Action(first)}),"value-equal shop received another shop's cache");
});

Console.WriteLine($"PASS {scenarios} scenarios, {checks} assertions");

sealed class ValueEqual(int value)
{
    public override bool Equals(object? obj) => obj is ValueEqual other && value==other.Value;
    public override int GetHashCode() => value;
    private int Value => value;
}
