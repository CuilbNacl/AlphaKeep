using System.IO.Pipes;
namespace AlphaKeep;
public sealed class Bridge:IDisposable {
 public event Action<JsonElement>? Received;
 public event Action<string>? Failure;
 NamedPipeServerStream? channel;
 NamedPipeServerStream? events;
 Process? worker;
 StreamWriter? writer;
 readonly SemaphoreSlim serial=new(1,1);
 public bool Online=>writer!=null && worker is {HasExited:false};
 public async Task Open(string runtime,string home){
    Dispose();
    Directory.CreateDirectory(home);
    var name="AlphaKeep-"+Guid.NewGuid().ToString("N");
    var server=channel=new NamedPipeServerStream(name,PipeDirection.InOut,1,PipeTransmissionMode.Byte,PipeOptions.Asynchronous|PipeOptions.CurrentUserOnly);
    var source=events=new NamedPipeServerStream(name+"-events",PipeDirection.InOut,1,PipeTransmissionMode.Byte,PipeOptions.Asynchronous|PipeOptions.CurrentUserOnly);
    var si=new ProcessStartInfo(Path.Combine(runtime,"python.exe")){
     WorkingDirectory=home,CreateNoWindow=true,UseShellExecute=false,
     RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8};
    foreach(var arg in new[]{"-IB","-X","utf8",Path.Combine(Packages.Bin,"engine","worker.py"),name,home})si.ArgumentList.Add(arg);
    var log=Path.Combine(home,"engine.log");
    var process=worker=new Process{StartInfo=si};
    void Log(object _,DataReceivedEventArgs e){
        if(!string.IsNullOrWhiteSpace(e.Data))try{lock(process)File.AppendAllText(log,e.Data+Environment.NewLine);}catch{}
    }
    process.OutputDataReceived+=Log;process.ErrorDataReceived+=Log;
    process.Start();process.BeginOutputReadLine();process.BeginErrorReadLine();
    var connected=Task.WhenAll(server.WaitForConnectionAsync(),source.WaitForConnectionAsync());
    var exit=process.WaitForExitAsync();
    if(await Task.WhenAny(connected,exit,Task.Delay(30000))!=connected)
        throw new Exception("引擎未连接，请检查运行环境。日志位于 "+log);
    await connected;
    if(channel!=server)return;
    writer=new StreamWriter(server,new UTF8Encoding(false),65536,true){AutoFlush=true,NewLine="\n"};
    _=Task.Run(async()=>{
       try{
          using var reader=new StreamReader(source,Encoding.UTF8,false,65536,true);
          while(await reader.ReadLineAsync() is string line){
            if(channel!=server)return;
            Received?.Invoke(JsonSerializer.Deserialize<JsonElement>(line));
          }
       }catch(Exception e){try{File.AppendAllText(log,e.Message);}catch{}}
       finally{if(channel==server)Failure?.Invoke("推理进程已退出。可以重新连接，未完成任务可续跑。");}
    });
 }
 public async Task Send(object data){
    await serial.WaitAsync();
    try{if(writer==null)throw new Exception("请先在组件管理连接运行环境");await writer.WriteLineAsync(JsonSerializer.Serialize(data));}
    finally{serial.Release();}
 }
 public void Dispose(){
    writer=null;
    var old=channel;channel=null;old?.Dispose();events?.Dispose();events=null;
    var proc=worker;worker=null;
    if(proc!=null)_=Task.Run(async()=>{try{await proc.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(5));}catch{try{proc.Kill(true);}catch{}}finally{proc.Dispose();}});
 }
}
