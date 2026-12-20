namespace AlphaKeep;
public partial class Studio {
 void Workspace(bool comp){
    var input=comp?"c_in":"in";var output=comp?"c_out":"out";
    Fill(controls,Card("文件位置",Folder(input,"输入文件夹"),Folder(output,"输出文件夹"),
       Row(Check(comp?"c_recursive":"recursive","递归子文件夹"),Check(comp?"c_avoid":"avoid","重名自动编号",()=>{if(!comp&&Flag("avoid")){Put("force",false);Navigate(0);}})),
       Text("队列为空时扫描输入文件夹。递归处理保留相对路径。",12)));
    string fmt="png=PNG|webp=WebP|jpeg=JPEG|same=跟随原图";
    if(comp){
       Fill(controls,Card("体积与格式",Line("体积上限",Row(Num("c_max_mb",true),Text("MB     ",13),PresetSize(1),PresetSize(5),PresetSize(10),PresetSize(20))),
          Line("输出格式",Select("c_fmt",fmt)),Line("最低质量",Row(Num("c_qmin"),Text("30 – 95，低于此质量时缩小尺寸",13))),
          Line("透明背景",Row(Check("c_keep_alpha","保留透明"),Select("c_bg","white=白色底|black=黑色底"))),
          Text("JPEG 不支持透明。已达标的同格式图片优先原样复制。",13)));
    }else{
       var fields=Row();
       var size=Select("size_mode","scale=按推理倍率|long=等比 · 长边|width=等比 · 宽|height=等比 · 高|exact=指定宽高（拉伸）",()=>Navigate(0));
       fields.Children.Add(size);
       if(Str("size_mode") is "exact" or "width")Fill(fields,Text("宽  ",13),Num("width"));
       if(Str("size_mode") is "exact" or "height")Fill(fields,Text("高  ",13),Num("height"));
       if(Str("size_mode")=="long")Fill(fields,Num("long_edge"),Text("px",13));
       var tiles=Row(Select("low_vram","auto=自动|on=低显存|off=手动分块",()=>Navigate(0)));
       if(Str("low_vram")=="off")Fill(tiles,Text("DiT  ",13),Select("dit","192|256|384|512|768|1024"),Text("VAE  ",13),Select("vae","256|384|512|1024|1280|1536"));
       var advanced=Stack(Line("色彩对齐",Select("align","wavelet=Wavelet 小波|adain=AdaIN 均值方差|nofix=关闭")),
          Line("有损质量",Row(Num("quality"),Text("50 – 100，适用于 JPEG 和 WebP",13))),
          Line("透明边缘",Row(Text("羽化  ",13),Num("mask_blur",true),Text("收缩  ",13),Num("mask_erode"),Text("px",13))),
          Line("体积上限",Row(Num("max_mb",true),Text("MB · 0 表示不限制",13))),
          Text("固定尺寸或用宽高命名时不再缩图。JPEG 会铺白底。",12),
          Line("命名规则",Field("template")),Text("{name} 原名  ·  {ext} 源格式  ·  {scale} 倍率  ·  {w} 宽  ·  {h} 高",12),
          Row(Check("clean","清理上次预览"),Check("keep_loaded","保留模型"),Check("oom_retry","显存不足自动降档")),
          Row(Check("prefetch","提前准备下一张图"),Check("keep_temp","保留中间文件")));
       if(Str("backend")=="dat2"||Str("backend")=="realesrgan"||Str("backend")=="realesrgan"){
           tiles.Children.Clear();tiles.Children.Add(Text("DAT2 · FP32 · 192 px 分块",13));
           advanced.Children[0].Visibility=Visibility.Collapsed;
       }
       var exp=new Expander{Header="高级设置   /   色彩、透明边缘、体积与命名",Content=advanced,IsExpanded=Flag("expanded")};
       exp.SetResourceReference(ForegroundProperty,"Ink");
       exp.Expanded+=(_,_)=>Put("expanded",true);exp.Collapsed+=(_,_)=>Put("expanded",false);
       Fill(controls,Card("放大参数",Line("放大模型",Select("backend","vosr2=VOSR2|dat2=IllustrationJaNai V1 DAT2|realesrgan=Real-ESRGAN Anime|realesrgan=Real-ESRGAN Anime",()=>Navigate(0))),Line("快速预设",Row(Preset("二次元立绘"),Preset("照片"),Preset("图标"),Preset("低显存"))),
          Line("推理倍率",Row(Str("backend")=="dat2"||Str("backend")=="realesrgan"||Str("backend")=="realesrgan"?(UIElement)Text("4 ×",14):Select("upscale","1=1 ×|2=2 ×|3=3 ×|4=4 ×"),Text("输出格式   ",13),Select("fmt",fmt))),
          Line("最终尺寸",fields),Line("显存模式",tiles),
          Line("透明裁剪",Row(Check("crop_alpha","仅推理有效区域"),Text("边距  ",13),Num("crop_margin"),Text("px",13))),
          Row(Check("preview","生成预览"),Check("force","覆盖已有输出",()=>{if(Flag("force")){Put("avoid",false);Navigate(0);}}))),Card("",exp));
    }
    Fill(content,controls);
    var drop=Btn("＋   选取图片",Pick,true);
    var intro=Text("拖入图片至窗口，成品写入输出目录。\n点“选取图片”则保存到原图旁。",13);
    var q=Card("",queueTitle,intro,Row(drop,Btn("清空",()=>{if(!running){files.Clear();RenderQueue();}})),queueBox);
    queueTitle.Margin=new Thickness(0,0,0,10);intro.Margin=new Thickness(0,0,0,9);
    Fill(right,q,Card("本次任务",meter,Row(Btn("任务与预览",()=>Navigate(2)),Btn("打开输出",()=>Open(lastOutput==""?Str(output):lastOutput))),Text(comp?"压缩支持 PNG、JPEG、WebP、BMP 和 TIFF。":"支持 PNG、JPEG 和 WebP。预检仅检查文件与尺寸。",12)),Card("最新结果",gallery));
    RenderQueue();
 }
 Button PresetSize(int n)=>Btn(n+" MB",()=>{Put("c_max_mb",n);Navigate(1);});
 Button Preset(string text)=>Btn(text,()=>{
   if(text=="低显存"){Put("low_vram","on");Put("oom_retry",true);Put("keep_loaded",false);}
   else{
     bool photo=text=="照片",icon=text=="图标";
     Put("fmt",photo?"same":"png");Put("upscale",photo?2:4);Put("low_vram","auto");Put("crop_alpha",!photo);Put("crop_margin",icon?16:32);Put("quality",95);
     Put("mask_blur",photo||icon?0:0.5);Put("mask_erode",0);Put("align",photo?"wavelet":icon?"nofix":"adain");
   }
   Navigate(0);status.Text="已套用预设 · "+text;
 });
 void Pick(){
   if(running)return;
   var d=new OpenFileDialog{Multiselect=true,Filter="图片|*.png;*.jpg;*.jpeg;*.webp"+(mode=="compress"?";*.bmp;*.tiff;*.tif":"")};
   if(d.ShowDialog()==true)AddFiles(d.FileNames,"src");
 }
 void AddFiles(string[] paths,string source){
    foreach(var path in paths){
       if(Directory.Exists(path)){Put(mode=="compress"?"c_in":"in",path);Navigate(page);continue;}
       var ext=Path.GetExtension(path).ToLowerInvariant();
       if(ext is not (".png" or ".jpg" or ".jpeg" or ".webp")&&!(mode=="compress"&&ext is ".bmp" or ".tif" or ".tiff"))continue;
       if(!files.Any(f=>f.path.Equals(path,StringComparison.OrdinalIgnoreCase)))files.Add((path,source));
    }
    RenderQueue();
 }
 void RenderQueue(){
    queueTitle.Text="文件队列    "+files.Count;
    queueBox.Children.Clear();
    foreach(var f in files.Take(100)){
       var remove=Btn("×",()=>{if(!running){files.Remove(f);RenderQueue();}});remove.Padding=new Thickness(7,3,7,3);DockPanel.SetDock(remove,Dock.Right);
       var item=Text(Path.GetFileName(f.path),13,true);item.TextWrapping=TextWrapping.NoWrap;item.TextTrimming=TextTrimming.CharacterEllipsis;item.ToolTip=f.path;
       Fill(queueBox,Fill(new DockPanel(),remove,Stack(item,Text(f.mode=="drop"?"输出目录":"原图旁",11))));
    }
    if(files.Count>100)Fill(queueBox,Text("另有 "+(files.Count-100)+" 张",12));
 }
 void Fail(string message){
    ready=running=connecting=false;engine.Text="未连接";status.Text="引擎未就绪";details.Text=message;bar.IsIndeterminate=false;Refresh();
    if(testing)TestFail(message);
 }
 async void Send(string op){
    try{await bridge.Send(new{op});}catch(Exception ex){Fail(ex.Message);}
 }
 async void Connect(){
    if(connecting||running||downloading)return;
    if(!File.Exists(Path.Combine(Str("runtime"),"python.exe"))){Navigate(3);status.Text="请下载或导入运行环境";return;}
    connecting=true;ready=false;engine.Text="正在启动…";status.Text="正在连接推理引擎";Refresh();
    try{await bridge.Open(Str("runtime"),home);}catch(Exception ex){Fail(ex.Message);}
 }
 async void StartJob(string action="",bool check=false){
    if(running||connecting||downloading)return;
    if(!ready){Connect();details.Text="引擎连接后请再次开始。";return;}
    if(mode=="upscale"&&!check&&Str("backend")!="dat2"&&Str("backend")!="realesrgan"&&!Packages.List("models").All(x=>File.Exists(Path.Combine(Str("models"),x.name)))){
      status.Text="请先下载或导入模型";Navigate(3);return;}
    if(action==""&&!check&&(resume.Visibility==Visibility.Visible||retry.Visibility==Visibility.Visible)&&!testing&&
       MessageBox.Show("开始新任务会替换本模式的未完成记录，继续吗？","留白",MessageBoxButton.OKCancel)!=MessageBoxResult.OK)return;
    if(action==""&&mode=="upscale"&&files.Any(f=>Path.GetExtension(f.path).ToLowerInvariant() is ".bmp" or ".tif" or ".tiff")){status.Text="请移除仅支持压缩的 BMP / TIFF";return;}
    if(string.IsNullOrWhiteSpace(Str(mode=="compress"?"c_out":"out"))){status.Text="请选择输出文件夹";return;}
    Save();running=true;Refresh();status.Text="正在准备任务";log.Clear();bar.IsIndeterminate=true;gallery.Children.Clear();
    try{await bridge.Send(new{op="start",mode,action,dry=check,models=Str("models"),settings,tasks=files.Select(f=>new{f.path,f.mode}).ToArray()});}
    catch(Exception ex){Fail(ex.Message);}
 }
 void Receive(JsonElement data){
    string S(string k)=>data.GetProperty(k).ToString();
    switch(S("event")){
      case "starting":engine.Text="正在载入依赖…";break;
      case "ready":
        connecting=false;ready=true;device=S("hardware");engine.Text=device;
        status.Text="推理引擎已连接";details.Text=device;Send("monitor");if(page==4)Navigate(4);if(testing)TestNext();break;
      case "error":running=connecting=false;status.Text="任务未完成";details.Text=S("message");bar.IsIndeterminate=false;if(testing)TestFail(details.Text);break;
      case "notice":details.Text=S("message");break;
      case "monitor":meter.Text=S("text");break;
      case "records":records=data;break;
      case "history":
        past.Children.Clear();
        foreach(var row in data.GetProperty("rows").EnumerateArray()){
          var path=row[3].ToString();
          Fill(past,Row(Btn("目录",()=>Open(path)),Text($"{row[0]}   ·   {(row[1].ToString()=="compress"?"压缩":"放大")}   ·   {row[2]}   ·   {row[4]} s",13)));
        }break;
      case "preview":
        var paths=data.GetProperty("paths").EnumerateArray().Select(x=>x.ToString()).ToArray();
        if(testing){TestPreview(paths);break;}
        ShowPair(paths,S("lease"));break;
      case "finished":case "progress":
        bool end=S("event")=="finished";
        if(!end&&!running)return;
        var st=data.GetProperty("state");int N(string key)=>st.GetProperty(key).GetInt32();
        var logs=st.GetProperty("log").EnumerateArray().Select(x=>x.ToString()).ToArray();
        if(!end&&st.GetProperty("paused").GetBoolean()){pause.Content="继续";status.Text=st.GetProperty("at_pause").GetBoolean()?"已暂停":"等待分块结束";}
        else{pause.Content="暂停";status.Text=end?st.GetProperty("stat").ToString():$"{N("cur")} / {N("n")}   {st.GetProperty("stage")}";}
        log.Text=string.Join(Environment.NewLine,logs);log.ScrollToEnd();
        bar.IsIndeterminate=!end&&N("total")==0;
        bar.Value=end?1:Math.Clamp((double)N("done")/Math.Max(1,N("total")),0,1);
        details.Text=logs.LastOrDefault()??"";
        if(end){
          running=false;lastOutput=S("output");
          if(st.GetProperty("result").TryGetProperty("cancelled",out var stopped)&&stopped.GetBoolean())status.Text="已取消 · 未完成任务可续跑";
          var result=st.GetProperty("result");
          if(result.TryGetProperty("completed",out var completed)){
            var done=completed.EnumerateArray().Select(e=>e.ToString()).ToHashSet(StringComparer.OrdinalIgnoreCase);
            files.RemoveAll(f=>done.Contains(f.path));RenderQueue();
          }
          RenderGallery(st.GetProperty("previews").EnumerateArray().ToArray(),0);
          if(testing)TestNext(st);
        }break;
    }
    Refresh();
 }
 async void ShowPair(string[] paths,string lease){
    try{
       status.Text="正在读取预览…";
       var viewer=await CompareWindow.Create(paths);
       if(closing)return;
       viewer.Owner=this;status.Text="预览已就绪";viewer.ShowDialog();
       await viewer.Surface.DetailReady;
    }catch(Exception e){if(!closing)MessageBox.Show("无法打开完整预览："+e.Message);}
    finally{if(lease!=""&&!closing)try{await bridge.Send(new{op="release",lease});}catch(Exception ex){details.Text=ex.Message;}}
 }
 void RenderGallery(JsonElement[] results,int offset){
    const int size=6;
    gallery.Children.Clear();
    if(results.Length>size){
       var prev=Btn("上一页",()=>RenderGallery(results,offset-size));prev.IsEnabled=offset>0;
       var next=Btn("下一页",()=>RenderGallery(results,offset+size));next.IsEnabled=offset+size<results.Length;
       gallery.Children.Add(Row(prev,Text($"{offset/size+1} / {(results.Length+size-1)/size}"),next));
    }
    foreach(var item in results.Skip(offset).Take(size))ShowResult(item);
 }
 void ShowResult(JsonElement v){
    string Get(string key)=>v.TryGetProperty(key,out var value)?value.ToString():"";
    var a=Get("orig_path");var b=Get("final_path");var main=Get("main_path");var edge=Get("edge_path");
    var thumb=new Image{MaxHeight=155,Stretch=Stretch.Uniform};
    bool loading=false;
    thumb.Loaded+=async(_,_)=>{
       if(main==""||loading||thumb.Source!=null)return;
       loading=true;
       try{thumb.Source=await Task.Run(()=>CompareWindow.Load(main,450));}
       catch(Exception ex){details.Text="缩略图读取失败 "+ex.Message;thumb.ToolTip=details.Text;}
       finally{loading=false;}
    };
    var button=Btn("",async()=>{
       if(!File.Exists(b)){status.Text="找不到成品";return;}
       if(!File.Exists(a)){status.Text="无法确认原图，仅打开成品";Open(b);return;}
       try{await bridge.Send(new{op="preview",paths=new[]{a,b},hashes=v.GetProperty("hashes")});}catch(Exception ex){details.Text=ex.Message;}
    });
    button.Content=Stack(thumb,Text(Get("name"),13,true),Text(Get("dims")+"   ·   "+Get("size_mb")+" MB  "+Get("warning"),12));
    button.HorizontalContentAlignment=HorizontalAlignment.Stretch;
    var actions=Row(Btn("打开成品",()=>Open(b)));
    if(File.Exists(edge))actions.Children.Add(Btn("边缘预览",()=>Open(edge)));
    Fill(gallery,button,actions);
 }
}
