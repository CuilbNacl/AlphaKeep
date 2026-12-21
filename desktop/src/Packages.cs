global using System;
global using System.IO;
global using System.Linq;
global using System.Collections.Generic;
global using System.Threading;
global using System.Threading.Tasks;
global using System.Diagnostics;
global using System.Text;
global using System.Text.Json;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Net.Http;
using System.Net;
using System.Net.Http.Headers;

namespace AlphaKeep;
public record Part(string name,long size,string hash,string[] urls);
public class Packages {
 public static readonly string Bin=Directory.Exists(Path.Combine(AppContext.BaseDirectory,"app"))?Path.Combine(AppContext.BaseDirectory,"app"):AppContext.BaseDirectory;
 public static Part[] List(string id)=>JsonSerializer.Deserialize<Part[]>(File.ReadAllText(Path.Combine(Bin,id+".json")))!;
 static readonly HttpClient http=new(){Timeout=TimeSpan.FromMinutes(3)};
 public Action<string,double> Report=(_,_)=>{};
 public volatile bool Paused;
 public int Source;
 public Action<string,string>? Register;
 public static long Required(Part part,long partial,bool resume)=>resume&&partial>=0&&partial<part.size?part.size-partial:part.size;
 static void Space(string dir,long bytes){
    if(bytes<=0)return;
    var drive=new DriveInfo(Path.GetPathRoot(Path.GetFullPath(dir))!);
    if(drive.AvailableFreeSpace<bytes+64L*1024*1024)
       throw new IOException($"磁盘空间不足，当前步骤还需要 {bytes/1048576d:F0} MB 和 64 MB 余量。");
 }
 public static Dictionary<string,string> Inventory(string flavor){
    using var stream=File.OpenRead(Path.Combine(Bin,flavor+".inventory.gz"));
    using var gzip=new GZipStream(stream,CompressionMode.Decompress);
    return JsonSerializer.Deserialize<Dictionary<string,string>>(gzip)!;
 }
 static bool CanReuse(string folder,string flavor){
    var marker=Path.Combine(folder,".alphakeep-runtime");
    return File.Exists(marker)&&File.ReadAllText(marker)==flavor&&File.Exists(Path.Combine(folder,"python.exe"));
 }
 public CancellationToken Token;
 public static async Task<bool> Valid(string path,Part part,CancellationToken token){
    if(!File.Exists(path)||new FileInfo(path).Length!=part.size)return false;
    await using var file=File.OpenRead(path);
    return Convert.ToHexString(await SHA256.HashDataAsync(file,token)).Equals(part.hash,StringComparison.OrdinalIgnoreCase);
 }
 async Task Wait(){
    while(Paused)await Task.Delay(200,Token);
    Token.ThrowIfCancellationRequested();
 }
 async Task Fetch(Part part,string dir,long offset,long total,bool verify,string id){
    var path=Path.Combine(dir,part.name);
    Report("正在校验  "+part.name,(double)offset/total);
    await Wait();
    if(await Valid(path,part,Token))return;
    if(verify)throw new InvalidDataException("缺失或校验不通过："+part.name);
    Directory.CreateDirectory(Path.GetDirectoryName(path)!);
    var tmp=path+".part";
    if(!File.Exists(path))Register?.Invoke(dir,(id is "models" or "dat2" or "realesrgan"?"model:":"package:")+part.name);
    for(int n=0;n<4;n++){
      await Wait();
      try{
        long start=File.Exists(tmp)?new FileInfo(tmp).Length:0;
        if(start>=part.size){
           if(await Valid(tmp,part,Token)){File.Move(tmp,path,true);return;}
           File.Delete(tmp);start=0;
        }
        Space(dir,Required(part,start,true));
        var url=part.urls[(Source+n)%part.urls.Length];
        using var req=new HttpRequestMessage(HttpMethod.Get,url);
        req.Headers.UserAgent.ParseAdd("AlphaKeep/2.0");
        if(start>0)req.Headers.Range=new RangeHeaderValue(start,null);
        using var res=await http.SendAsync(req,HttpCompletionOption.ResponseHeadersRead,Token);
        res.EnsureSuccessStatusCode();
        if(res.StatusCode==HttpStatusCode.PartialContent){
          if(res.Content.Headers.ContentRange?.From!=start)throw new IOException("分段位置不匹配");
        }else start=0;
        Space(dir,Required(part,start,res.StatusCode==HttpStatusCode.PartialContent));
        var watch=Stopwatch.StartNew();long done=start,last=-500;
        await using(var input=await res.Content.ReadAsStreamAsync(Token))
        await using(var file=new FileStream(tmp,start==0?FileMode.Create:FileMode.Append,FileAccess.Write,FileShare.Read,131072,true)){
          byte[] buf=new byte[262144];
          while(true){
            await Wait();
            int count=await input.ReadAsync(buf.AsMemory(),Token).AsTask().WaitAsync(TimeSpan.FromSeconds(80),Token);
            if(count==0)break;
            done+=count;
            if(done>part.size)throw new InvalidDataException("下载文件过大");
            await file.WriteAsync(buf.AsMemory(0,count),Token);
            if(watch.ElapsedMilliseconds-last>250){
              last=watch.ElapsedMilliseconds;
              double rate=(done-start)/Math.Max(.01,watch.Elapsed.TotalSeconds);
              Report($"{part.name}   ·   {(offset+done)/1048576d:F0} / {total/1048576d:F0} MB   ·   {rate/1048576:F1} MB/s   ·   约 {(total-offset-done)/Math.Max(rate,1):F0} 秒",(offset+done)/(double)total);
            }
          }
        }
        if(done<part.size)throw new IOException("下载中断");
        Report("SHA-256 校验  "+part.name,(offset+done)/(double)total);
        if(!await Valid(tmp,part,Token)){File.Delete(tmp);throw new InvalidDataException("文件校验失败");}
        File.Move(tmp,path,true);return;
      }catch(Exception ex)when(!Token.IsCancellationRequested&&n<3){
        Report("正在重试或切换下载源 · "+ex.Message,offset/(double)total);
        await Task.Delay(1200,Token);
      }
    }
 }
 public async Task Download(string id,string dir,bool verify=false){
    var items=List(id);long total=items.Sum(p=>p.size),offset=0;
    foreach(var p in items){await Fetch(p,dir,offset,total,verify,id); offset+=p.size;}
    Report("全部文件已通过 SHA-256 校验",1);
 }
 public static async Task<string> Probe(string folder,CancellationToken token){
   var si=new ProcessStartInfo(Path.Combine(folder,"python.exe")){UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true,WorkingDirectory=folder};
   si.ArgumentList.Add("-IB");si.ArgumentList.Add("-c");
   si.ArgumentList.Add("import sys,torch,numpy,PIL,safetensors;print(sys.version.split()[0],torch.__version__,torch.cuda.get_device_name() if torch.cuda.is_available() else 'CPU')");
   using var p=Process.Start(si)!;
   var stdout=p.StandardOutput.ReadToEndAsync();var stderr=p.StandardError.ReadToEndAsync();
   try{await p.WaitForExitAsync(token).WaitAsync(TimeSpan.FromMinutes(3),token);}
   catch{if(!p.HasExited)p.Kill(true);throw;}
   if(p.ExitCode!=0)throw new Exception("运行环境自检失败 "+await stderr);
   return (await stdout).Trim();
 }
 public async Task<string> Install(string root,string flavor){
   Directory.CreateDirectory(root);
   foreach(var existing in Directory.EnumerateDirectories(root,"runtime-"+flavor+"-*").OrderByDescending(Directory.GetLastWriteTimeUtc)){
      if(!CanReuse(existing,flavor))continue;
      try{
        Report("正在校验已安装的同版本组件…",0);
        var inventory=Inventory(flavor);
        bool ok=true;
        foreach(var item in inventory){
           Token.ThrowIfCancellationRequested();
           var path=Path.Combine(existing,item.Key);
           if(!File.Exists(path)||!await Valid(path,new Part(item.Key,new FileInfo(path).Length,item.Value,[]),Token)){ok=false;break;}
        }
        if(!ok)continue;
        var status=await Probe(existing,Token);
        Report("已复用运行环境 "+status,1);
        return existing;
      }catch(Exception ex)when(!Token.IsCancellationRequested){Report("环境自检未通过："+ex.Message,0);}
   }
   string cache=Path.Combine(root,"packages");
   await Download(flavor,cache);
   long expanded=0;
   foreach(var item in List(flavor)){
       using var zip=ZipFile.OpenRead(Path.Combine(cache,item.name));
       expanded+=zip.Entries.Sum(e=>((e.Length+4095)/4096)*4096);
   }
   Space(root,expanded);
   string staging=Path.Combine(root,"runtime-"+flavor+"-"+Guid.NewGuid().ToString("N")[..8]);
   Directory.CreateDirectory(staging);
   try{
     foreach(var item in List(flavor)){
       await Wait();
       Report("安装组件  "+item.name,1);
       var dest=item.name.EndsWith(".zip")?staging:Path.Combine(staging,"Lib","site-packages");
       ZipFile.ExtractToDirectory(Path.Combine(cache,item.name),dest,true);
     }
     File.WriteAllText(Path.Combine(staging,"python311._pth"),"python311.zip\r\n.\r\nLib\\site-packages\r\nimport site\r\n");
     Report("验证推理环境…",1);
     var status=await Probe(staging,Token);
     Report(status,1);
     File.WriteAllText(Path.Combine(staging,".alphakeep-runtime"),flavor);
     Register?.Invoke(staging,flavor);
     return staging;
   }catch{Directory.Delete(staging,true);throw;}
 }
}
