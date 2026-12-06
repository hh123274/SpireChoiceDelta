using System.Reflection;
using System.Runtime.Loader;
using Godot;

// Uses only Godot's managed value types; no game process or native UI calls.
string game=Path.GetFullPath(args[0]),addon=Path.GetFullPath(args[1]);
string[] paths={Path.Combine(game,"data_sts2_windows_x86_64"),Path.Combine(game,"mods","SpireAdvisor"),Path.GetDirectoryName(addon)!};
AssemblyLoadContext.Default.Resolving+=(_,name)=>
{
    foreach(string path in paths)
        if(File.Exists(Path.Combine(path,name.Name+".dll")))return AssemblyLoadContext.Default.LoadFromAssemblyPath(Path.Combine(path,name.Name+".dll"));
    return null;
};
var type=AssemblyLoadContext.Default.LoadFromAssemblyPath(addon).GetType("SpireChoiceDelta.ChoiceHighlights",true)!;
var bounds=type.GetMethod("TransformBounds",BindingFlags.NonPublic|BindingFlags.Static)!
    .CreateDelegate<Func<Transform2D,Rect2,Rect2>>();
int checks=0;
void Check(bool okay,string message) { if(!okay)throw new Exception(message);checks++; }
Random random=new(19574);
for(int i=0;i<1200;i++)
{
    float F()=>random.NextSingle()*20-10;
    Transform2D t=new(new Vector2(F(),F()),new Vector2(F(),F()),new Vector2(F(),F()));
    Rect2 local=new(F(),F(),i%13==0?0:Math.Abs(F()),i%17==0?0:Math.Abs(F()));
    Rect2 actual=bounds(t,local);
    Vector2[] points={t*local.Position,t*new Vector2(local.End.X,local.Position.Y),t*local.End,t*new Vector2(local.Position.X,local.End.Y)};
    float left=points.Min(p=>p.X),right=points.Max(p=>p.X),top=points.Min(p=>p.Y),bottom=points.Max(p=>p.Y);
    Check(Math.Abs(actual.Position.X-left)<.0001f && Math.Abs(actual.Position.Y-top)<.0001f &&
        Math.Abs(actual.Size.X-(right-left))<.0001f && Math.Abs(actual.Size.Y-(bottom-top))<.0001f,"Affine bounds changed");
}
// A tight loop proves this production geometry helper does not allocate an
// array/enumerator per mark. Warm up the delegate before measuring.
Transform2D sample=Transform2D.Identity;Rect2 rectangle=new(-150,-211,300,422);float sink=0;
for(int i=0;i<10000;i++)sink+=bounds(sample,rectangle).Size.X;
long before=GC.GetAllocatedBytesForCurrentThread();
for(int i=0;i<100000;i++)sink+=bounds(sample,rectangle).Size.Y;
long allocated=GC.GetAllocatedBytesForCurrentThread()-before;
Check(allocated==0,"Geometry allocated "+allocated+" bytes");
Console.WriteLine($"PASS: {checks} affine/degenerate geometry and zero-allocation checks; {allocated} bytes / 100000 calls; sink {sink}");
