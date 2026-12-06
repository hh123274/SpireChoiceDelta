using System.Diagnostics;
using System.Text.Json.Nodes;
using SpireChoiceDelta;

string testRoot=Path.GetFullPath(args[0]);
string python=Path.GetFullPath(args[1]);
string runtime=Path.Combine(testRoot,"runtime",Guid.NewGuid().ToString("N"));
Directory.CreateDirectory(Path.Combine(runtime,"engine"));
File.WriteAllText(Path.Combine(runtime,"python-path.txt"),python);
File.WriteAllText(Path.Combine(runtime,"engine","worker.py"),"""
import json, os, pathlib, sys, threading, time
lock=threading.Lock()
events=pathlib.Path('events.jsonl')
def record(obj):
    with lock:
        with events.open('a',encoding='utf8') as stream:
            stream.write(json.dumps(obj)+'\n')
def emit(obj):
    with lock:
        print(json.dumps(obj),flush=True)
def run(job):
    time.sleep(job.get('delay_ms',0)/1000)
    # Deliberately deliver even cancelled old work to exercise the host gate.
    emit(dict(ok=True,serial=job['serial'],pid=os.getpid()))
record(dict(kind='start',pid=os.getpid()))
for line in sys.stdin:
    job=json.loads(line)
    if job.get('op')=='cancel':
        record(dict(kind='cancel',serial=job['serial'],pid=os.getpid()))
        emit(dict(ok=False,cancelled=True,serial=job['serial'],pid=os.getpid()))
    else:
        record(dict(kind='job',serial=job['serial'],pid=os.getpid()))
        threading.Thread(target=run,args=(job,),daemon=True).start()
""");
int checks=0;
void Check(bool okay,string message) { if(!okay)throw new Exception(message);checks++; }
List<JsonObject> Events()
{
    string path=Path.Combine(runtime,"events.jsonl");
    if(!File.Exists(path))return new();
    var result=new List<JsonObject>();
    using var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete);
    using var reader=new StreamReader(stream);
    while(reader.ReadLine() is {} line)
        try { if(JsonNode.Parse(line) is JsonObject value)result.Add(value); }catch(System.Text.Json.JsonException) { }
    return result;
}
void WaitFor(Func<bool> ready,string label,int timeout=5000)
{
    var watch=Stopwatch.StartNew();
    while(!ready()) { if(watch.ElapsedMilliseconds>timeout)throw new Exception("Timeout: "+label);Thread.Sleep(5); }
}
using Worker worker=new(runtime,runtime,"127.0.0.1",1,message=>Console.Error.WriteLine("Worker log: "+message));
JsonObject Payload(long serial,int delay=0)=>new() { ["serial"]=serial,["delay_ms"]=delay };
bool Received(long serial)=>Events().Any(e=>e["kind"]?.GetValue<string>()=="job" && e["serial"]?.GetValue<long>()==serial);
JsonObject Result(long serial)
{
    JsonObject? result=null;
    WaitFor(()=>
    {
        result=worker.TakeResult();
        if(result is null)return false;
        Check(result["serial"]!.GetValue<long>()==serial,"Leaked stale result: "+result);
        return true;
    },"result "+serial);
    return result!;
}
int caller=Environment.CurrentManagedThreadId,builder=caller;
worker.Post(1,()=> { builder=Environment.CurrentManagedThreadId;return Payload(1,180); });
WaitFor(()=>Received(1),"first accepted job");
Check(builder!=caller,"JSON builder ran on caller thread");
worker.Post(2,()=>Payload(2,5));
JsonObject second=Result(2);int pid=second["pid"]!.GetValue<int>();
Thread.Sleep(250);
Check(worker.TakeResult() is null,"Late first response escaped serial filter");
Check(Events().Any(e=>e["kind"]?.GetValue<string>()=="cancel" && e["serial"]?.GetValue<int>()==1),"Old inflight request was not cancelled by serial");
worker.Post(3,()=>Payload(3,160));WaitFor(()=>Received(3),"cancel target");
worker.Cancel();Thread.Sleep(220);
Check(worker.TakeResult() is null,"Cancelled response leaked");
worker.Post(4,()=>Payload(4));Check(Result(4)["pid"]!.GetValue<int>()==pid,"Normal cancellation restarted healthy Python");

// Block the one background builder so all subsequent posts deterministically
// coalesce into the latest slot, without depending on machine scheduling.
using ManualResetEventSlim entered=new(),release=new();int built=0;
worker.Post(5,()=> { entered.Set();if(!release.Wait(5000))throw new Exception("release timed out");return Payload(5); });
Check(entered.Wait(5000),"Background builder did not start");
for(long serial=6;serial<=100;serial++)
{
    long current=serial;
    worker.Post(current,()=> { Interlocked.Increment(ref built);return Payload(current); });
}
release.Set();Check(Result(100)["pid"]!.GetValue<int>()==pid,"Coalescing restarted healthy Python");
Check(built==1,"Superseded queued JSON builders ran: "+built);
Check(!Events().Any(e=>e["kind"]?.GetValue<string>()=="job" && e["serial"]!.GetValue<long>() is >=5 and <100),"Superseded queued job reached Python");
Check(Events().Count(e=>e["kind"]?.GetValue<string>()=="start")==1,"Normal transport restarted Python");

worker.Post(101,()=>throw new InvalidOperationException("intentional JSON builder failure"));
JsonObject failure=Result(101);
Check(failure["ok"]?.GetValue<bool>()==false && failure["error"]!.GetValue<string>().Contains("intentional"),"Builder exception was not reported");
worker.Post(102,()=>Payload(102));Check(Result(102)["ok"]!.GetValue<bool>(),"Worker did not recover after builder failure");

using ManualResetEventSlim oldEntered=new(),oldRelease=new();
worker.Post(103,()=> { oldEntered.Set();oldRelease.Wait(5000);throw new InvalidOperationException("stale builder failure"); });
Check(oldEntered.Wait(5000),"Stale builder test did not start");
worker.Post(104,()=>Payload(104));oldRelease.Set();
Check(Result(104)["ok"]!.GetValue<bool>(),"Stale builder failure replaced latest request");
Thread.Sleep(50);Check(worker.TakeResult() is null,"Stale error leaked after latest result");
Console.WriteLine($"PASS: {checks} asynchronous transport checks; normal sequence reused Python PID {pid}; logs {runtime}");
