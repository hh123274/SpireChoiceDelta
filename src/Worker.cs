using System.Diagnostics;
using System.Text;
using System.Text.Json.Nodes;

namespace SpireChoiceDelta;

internal sealed class Worker : IDisposable
{
    private readonly string _mod, _advisor, _host;
    private readonly int _port;
    private readonly Action<string> _log;
    private readonly object _gate = new();
    private readonly AutoResetEvent _wake = new(false);
    private sealed record Job(long Serial,Func<JsonObject> Build);
    private Job? _pending;
    private JsonObject? _result;
    private long _latestRequested;
    private bool _cancelRequested;
    private Process? _process;
    private volatile bool _stop;

    internal Worker(string mod, string advisor, string host, int port, Action<string> log)
    {
        (_mod, _advisor, _host, _port, _log) = (mod, advisor, host, port, log);
        new Thread(Run) { IsBackground = true, Name = "SpireChoiceDelta.worker" }.Start();
    }

    internal void Post(long serial,Func<JsonObject> build)
    {
        lock (_gate) { _latestRequested=serial;_pending=new Job(serial,build);_result=null; }
        _wake.Set();
    }

    internal void Cancel()
    {
        lock (_gate) { _latestRequested=0;_pending=null;_result=null;_cancelRequested=true; }
        _wake.Set();
    }

    internal JsonObject? TakeResult()
    {
        lock (_gate)
        {
            var r = _result;
            _result = null;
            return r;
        }
    }

    private Process Start()
    {
        string user = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        string[] candidates = {
            Path.Combine(user, ".spireadvisor", "py311", "python.exe"),
            Path.Combine(user, ".spireadvisor", "venv", "Scripts", "python.exe"),
            Path.Combine(_advisor, ".venv", "Scripts", "python.exe")
        };
        string? python = candidates.FirstOrDefault(File.Exists);
        string configPath = Path.Combine(_mod, "python-path.txt");
        if (File.Exists(configPath)) python = File.ReadAllText(configPath).Trim();
        if (python == null || !File.Exists(python)) throw new InvalidOperationException("未找到现有 Python；可在 python-path.txt 指定路径");
        ProcessStartInfo start = new(python)
        {
            UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false), StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8, WorkingDirectory = _mod
        };
        foreach (string arg in new[] { "-B", "-u", "-X", "utf8", Path.Combine(_mod, "engine", "worker.py"),
            "--vocab", Path.Combine(_advisor, "vocab"), "--host", _host, "--port", _port.ToString() }) start.ArgumentList.Add(arg);
        Process process = Process.Start(start) ?? throw new InvalidOperationException("无法启动评估进程");
        process.ErrorDataReceived += (_, e) => { if (e.Data != null) _log("Worker: " + e.Data); };
        process.BeginErrorReadLine();
        return process;
    }

    private void Run()
    {
        Task<string?>? read=null;
        long inflight=0;
        var timer=new Stopwatch();
        while (!_stop)
        {
            _wake.WaitOne(inflight==0?100:10);
            Job? job;bool cancel;
            lock (_gate) { job=_pending;_pending=null;cancel=_cancelRequested;_cancelRequested=false; }
            if (_stop)break;
            try
            {
                if((cancel||job is not null) && inflight!=0 && _process is { HasExited:false })
                {
                    Write(new JsonObject { ["op"]="cancel",["serial"]=inflight }.ToJsonString());
                    inflight=0;
                }
                if(job is not null)
                {
                    // JSON/Base64 work uses only immutable captured data and
                    // happens here, never in the game's frame callback.
                    string payload=job.Build().ToJsonString();
                    bool wanted;lock(_gate)wanted=_latestRequested==job.Serial;
                    if(wanted)
                    {
                        if(_process is null || _process.HasExited) { StopProcess();_process=Start();read=null; }
                        Write(payload);inflight=job.Serial;timer.Restart();
                    }
                }
                if(_process is not null)
                {
                    if(read is null)
                    {
                        // Windows redirected anonymous pipes can synchronously
                        // block even at ReadLineAsync's entry. Keep the sole
                        // stdout read off the cancellation/input pump thread.
                        Process readerProcess=_process;
                        read=Task.Run(()=>
                        {
                            try { return readerProcess.StandardOutput.ReadLine(); }
                            catch(IOException) { return null; }
                            catch(ObjectDisposedException) { return null; }
                        });
                    }
                    if(read.IsCompleted)
                    {
                        string? line=read.GetAwaiter().GetResult();read=null;
                        var answer=(line is null?null:JsonNode.Parse(line) as JsonObject) ?? throw new IOException("评估进程已停止");
                        long serial=answer["serial"]?.GetValue<long>()??-1;
                        if(serial==inflight)inflight=0;
                        lock(_gate)
                            if(serial==_latestRequested && answer["cancelled"]?.GetValue<bool>()!=true)_result=answer;
                    }
                }
                if(inflight!=0 && timer.Elapsed.TotalSeconds>40)throw new TimeoutException("胜率评估超时");
            }
            catch (Exception e)
            {
                StopProcess();
                long failed=job?.Serial??inflight;
                read=null;inflight=0;
                if(!_stop)
                {
                    lock(_gate)if(failed!=0 && failed==_latestRequested)
                        _result=new JsonObject { ["ok"]=false,["serial"]=failed,["error"]=e.Message };
                    _log(e.Message);
                }
            }
        }
        StopProcess();
    }

    private void Write(string line)
    {
        _process!.StandardInput.WriteLine(line);
        _process.StandardInput.Flush();
    }

    private void StopProcess()
    {
        Process? p = Interlocked.Exchange(ref _process, null);
        if (p == null) return;
        try { if (!p.HasExited) p.Kill(entireProcessTree: true); } catch { }
        p.Dispose();
    }

    public void Dispose()
    {
        _stop = true;
        _wake.Set();
        StopProcess();
    }
}
