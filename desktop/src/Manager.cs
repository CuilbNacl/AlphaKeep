namespace AlphaKeep;
public partial class Studio {
 readonly TextBlock downloadLabel=Text("等待操作",13);
 readonly ProgressBar downloadBar=new(){Maximum=1,Height=7,Foreground=ColorOf("#0C9986"),Margin=new Thickness(0,10,0,8)};
 bool downloading;
 CancellationTokenSource? downloadCancel;
 Packages? manager;
 string ManagedModels=>Path.Combine(Str("storage"),"models");
 string CudaStatus(){
    try{
      var si=new ProcessStartInfo("nvidia-smi"){UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,ArgumentList={"--query-gpu=name,driver_version","--format=csv,noheader,nounits"}};
      using var p=Process.Start(si)!;var text=p.StandardOutput.ReadToEnd().Trim();p.WaitForExit(3000);
      return p.ExitCode==0&&!string.IsNullOrWhiteSpace(text)?"检测到 NVIDIA CUDA 驱动 · "+text:"未检测到可用 NVIDIA CUDA 驱动";
    }catch{return "未检测到可用 NVIDIA CUDA 驱动";}
 }
 string Capacity(){
    try{var drive=new DriveInfo(Path.GetPathRoot(Path.GetFullPath(Str("storage")))!);return $"{drive.Name}   可用 {drive.AvailableFreeSpace/1073741824d:F1} GB";}
    catch{return "请选择可写入的本地目录";}
 }
 void Manager(){
    var root=Str("storage");var storage=Text(root,14,true);var capacity=Text(Capacity(),13);
    var select=Btn("更改位置",()=>{
        if(downloading||running)return;
        var path=Browse(root);if(path==null)return;
        var dest=Path.GetFileName(path).Equals("AlphaKeepData",StringComparison.OrdinalIgnoreCase)?path:Path.Combine(path,"AlphaKeepData");
        if(Str("in")==Path.Combine(root,"upscale_input"))Put("in",Path.Combine(dest,"upscale_input"));
        if(Str("out")==Path.Combine(root,"upscale_output"))Put("out",Path.Combine(dest,"upscale_output"));
        if(Str("c_in")==Path.Combine(root,"compress_input"))Put("c_in",Path.Combine(dest,"compress_input"));
        if(Str("c_out")==Path.Combine(root,"compress_output"))Put("c_out",Path.Combine(dest,"compress_output"));
        Put("storage",dest);Navigate(3);
    });
    downloadLabel.Text=downloadText;
    var transfer=Row(Btn("暂停 / 继续",()=>{if(manager!=null){manager.Paused=!manager.Paused;downloadLabel.Text=manager.Paused?"下载已暂停":"正在继续…";}}),Btn("取消下载",()=>downloadCancel?.Cancel()));
    var location=Card("组件存储位置",storage,capacity,Row(select,Btn("打开目录",()=>{Directory.CreateDirectory(root);Open(root);}),Btn("导入旧版目录",()=>Import("both"))),
       Row(Btn("复用 2.0 数据目录",Reuse),Text("选择含 models 和 runtime 的文件夹，免重复下载。",13)),
       Text("首次使用可选择旧版发布包，直接复用 python 和 models。更改位置只影响后续下载。",13));
    var cuda=Text(CudaStatus(),13);
    var runtime=Card("01    推理运行环境",cuda,Text(Str("runtime")==""?"未配置  ·  内置 Python 3.11 + PyTorch 2.11":Str("runtime"),13),
       Row(Select("flavor","cu128=NVIDIA · CUDA 12.8|cpu=CPU 兼容版"),Btn("下载安装",()=>Transfer("runtime"),true),Btn("导入环境",()=>Import("runtime")),Btn("自检",()=>Transfer("probe"))),
       Text("检测到驱动时优先使用 CUDA。未检测到时请安装 NVIDIA 驱动，或选择 CPU 兼容环境。应用只管理自己下载的 Python、PyTorch 和运行库。",12));
    var models=Card("02    VOSR2   ·   5 个权重与配置文件",Text(Str("models")==""?"未配置  ·  下载约 6.5 GB":Str("models"),13),
       Row(Select("source","auto=自动切换|ms=优先 ModelScope|hf=优先 Hugging Face"),Btn("下载 / 修复",()=>Transfer("models"),true),Btn("导入模型",()=>Import("models")),Btn("检查完整性",()=>Transfer("verify"))),
       Text("按 SHA-256 校验，支持断点续传。修复写入组件目录，导入的外部模型保持原样。",12),
       Row(Btn("下载 DAT2",()=>Transfer("dat2"),true),Btn("下载 Real-ESRGAN Anime",()=>Transfer("realesrgan"),true)),Row(Btn("打开模型目录",()=>Open(Str("models"))),Btn("移除托管模型",RemoveModels)));
    var report=Card("组件状态",downloadLabel,downloadBar,transfer);
    Fill(content,location,report,runtime,models);
 }
 void Reuse(){
   if(downloading||running||connecting)return;
   string? path=Browse();if(path==null)return;
   string? r=Directory.EnumerateDirectories(path,"runtime-*").Where(d=>File.Exists(Path.Combine(d,".alphakeep-runtime"))&&File.Exists(Path.Combine(d,"python.exe")))
      .OrderByDescending(d=>Path.GetFileName(d).StartsWith("runtime-"+Str("flavor")+"-")).ThenByDescending(Directory.GetLastWriteTimeUtc).FirstOrDefault();
   if(r==null||!Directory.Exists(Path.Combine(path,"models"))){status.Text="没有找到已下载的运行环境和模型";return;}
   if(MessageBox.Show("将从以下目录执行 Python 自检并校验模型。请确认来源可信。\n"+r,"复用本地组件",MessageBoxButton.YesNo)!=MessageBoxResult.Yes)return;
   Transfer("both",r,Path.Combine(path,"models"),path);
 }
 void Import(string kind){
   if(running||downloading||connecting)return;
   var path=Browse();if(path==null)return;
   var r=kind=="both"?Path.Combine(path,"python"):path;
   var m=kind=="both"?Path.Combine(path,"models"):path;
   if(kind!="models"&&(!File.Exists(Path.Combine(r,"python.exe"))||
     MessageBox.Show("只导入可信来源的 Python 环境。现在运行自检？","运行环境",MessageBoxButton.YesNo)!=MessageBoxResult.Yes))return;
   if(kind!="runtime"&&!Directory.Exists(m)){status.Text="未找到 models 文件夹";return;}
   Transfer(kind=="both"?"both":kind=="runtime"?"probe":"verify",r,m);
 }
 async void Transfer(string kind,string? runtime=null,string? models=null,string? reuse=null){
    if(downloading||running||connecting){status.Text="请等待当前操作完成";return;}
    var root=Str("storage");var r=runtime??Str("runtime");var m=models??Str("models");
    if(kind=="models"||kind=="dat2"||kind=="realesrgan")m=Path.Combine(root,"models");
    var flavor=Str("flavor");
    bool reconnect=false;
    downloading=true;Refresh();status.Text="正在处理组件";downloadCancel=new();
    manager=new Packages{Register=Maintenance.Track,Source=Str("source")=="hf"?1:0,Token=downloadCancel.Token,Report=(s,v)=>Dispatcher.BeginInvoke(()=>{
        downloadLabel.Text=downloadText=s;downloadBar.Value=v;
    })};
    var pkg=manager;
    try{
      if(kind=="models"||kind=="runtime"){ready=false;bridge.Dispose();engine.Text="正在安装…";}
      if(kind=="runtime"&&flavor=="cu128"&&CudaStatus().StartsWith("未检测到")){
        MessageBox.Show("未检测到可用 NVIDIA CUDA 驱动。请先安装或更新显卡驱动，再安装 CUDA 运行环境。","AlphaKeep",MessageBoxButton.OK,MessageBoxImage.Information);
        return;
      }
      string result="";
      if(kind=="runtime"){
        r=await Task.Run(()=>pkg.Install(root,flavor));

      }
      if(kind is "both" or "probe"){
        downloadLabel.Text="正在验证运行环境…";result=await Packages.Probe(r,pkg.Token);
      }
      if(kind is "both" or "verify" or "models" or "dat2" or "realesrgan"){
        if(string.IsNullOrWhiteSpace(m))throw new Exception("请先导入模型");
        await Task.Run(()=>pkg.Download(kind=="dat2"?"dat2":kind=="realesrgan"?"realesrgan":"models",m,kind!="models"));
        Put("models",m);result+="   VOSR2 完整性校验通过";
      }
      if(reuse!=null){
         foreach(var pair in new[]{("in","upscale_input"),("out","upscale_output"),("c_in","compress_input"),("c_out","compress_output")})
            if(Str(pair.Item1)==Path.Combine(root,pair.Item2))Put(pair.Item1,Path.Combine(reuse,pair.Item2));
         Put("storage",reuse);
      }
      if(kind is "both" or "probe" or "runtime")Put("runtime",r);if(kind=="dat2"||kind=="realesrgan")Put("models",m);
      Save();status.Text="组件已就绪";downloadText="已完成   "+result;
      reconnect=Str("runtime")!=""&&kind!="verify";
    }catch(OperationCanceledException){downloadText="已取消，重新下载可继续";status.Text="已取消";}
    catch(Exception ex){downloadText=ex.Message;status.Text="组件操作未完成";engine.Text=ready?device:"未连接";if(testing)TestFail(ex.ToString());}
    finally{
      downloading=false;manager=null;downloadCancel.Dispose();downloadCancel=null;
      if(!closing){if(page==3)Navigate(3);Refresh();if(reconnect)Connect();}
    }
 }
 async void RemoveModels(){
   if(downloading||running||connecting)return;
   var folder=ManagedModels;
   if(!Maintenance.Owns(folder)){MessageBox.Show("导入的模型不会被删除。");return;}
   
   if(MessageBox.Show("确定删除以下目录内由软件管理的模型？修改过的文件将保留。\n"+folder,"移除模型",MessageBoxButton.YesNo)!=MessageBoxResult.Yes)return;
   bridge.Dispose();ready=false;engine.Text="未连接";
   downloading=true;Refresh();try{
   var report=await Task.Run(()=>Maintenance.Clean(true,false,false,folder));
   if(report!="")MessageBox.Show(report);
   if(Str("models")==folder)Put("models","");
   }catch(Exception ex){MessageBox.Show(ex.Message);}finally{downloading=false;Navigate(3);Refresh();}
 }
 void Preferences(){
   Fill(content,Card("界面和启动",Line("外观",Select("theme","light=浅色|dark=深色",Theme)),
        Row(Check("autostart","启动时连接运行环境"),Check("monitor","显示资源占用")),Text("推理引擎单独运行。启动后首次放大时才载入模型。",13)),
        Card("默认目录",Folder("in","放大输入"),Folder("out","放大输出"),Folder("c_in","压缩输入"),Folder("c_out","压缩输出")),
        Card("本地数据",Text(home,13),Row(Btn("打开配置目录",()=>Open(home)),Btn("导入 1.x 设置",ImportSettings),Btn("保存设置",()=>{Save();status.Text="设置已保存";}))));
 }
 void ImportSettings(){
    var dialog=new OpenFileDialog{Filter="AlphaKeep 设置|*.json"};
    if(dialog.ShowDialog()!=true)return;
    var old=JsonNode.Parse(File.ReadAllText(dialog.FileName))!.AsObject();
    foreach(var entry in old){
      if(entry.Key is "runtime" or "models" or "storage" or "force" or "autostart")continue;
      if(settings[entry.Key]?.GetValueKind()==entry.Value?.GetValueKind()&&entry.Value!=null)settings[entry.Key]=entry.Value.DeepClone();
    }
    Save();Theme();Navigate(5);status.Text="已导入旧版设置";
 }
 void LocalUpdate(){
    var d=new OpenFileDialog{Filter="AlphaKeep 安装程序|AlphaKeep*Setup*.exe"};
    if(d.ShowDialog()==true){
       var info=FileVersionInfo.GetVersionInfo(d.FileName);
       MessageBox.Show("当前版本 2.0.6\n安装包版本 "+info.FileVersion+"\n本地测试版未开启在线更新。请退出后手动运行可信的更新包。");
    }
 }
}

