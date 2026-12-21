using System.Windows.Threading;
using System.Windows.Controls.Primitives;
using System.Globalization;
namespace AlphaKeep;

public partial class Studio:Window {
 readonly string home;
 readonly JsonObject settings=new();
 readonly Bridge bridge=new();
 readonly StackPanel nav=new(),content=new(),queueBox=new(),gallery=new(),past=new();
 readonly TextBlock title=Text("",25,true),sub=Text("",13),engine=Text("未连接",12),status=Text("准备就绪",15,true),details=Text("",12),meter=Text("",13),queueTitle=Text("文件队列",16,true);
 readonly ProgressBar bar=new(){Height=7,Maximum=1,Margin=new Thickness(0,10,0,8),Foreground=ColorOf("#0C9986")};
 readonly TextBox log=new(){IsReadOnly=true,AcceptsReturn=true,Height=180,TextWrapping=TextWrapping.Wrap,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,FontSize=12};
 readonly ScrollViewer scroller=new(){VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
 readonly List<(string path,string mode)> files=new();
 readonly List<Button> tabs=new();
 readonly string[] names=["图像放大","图片压缩","任务中心","组件管理","资源监控","软件设置","关于"];
 readonly string[] desc=["选择素材、设定尺寸与透明边缘","控制体积、格式和透明背景","运行日志、成品预览与历史记录","管理运行环境和 VOSR2 权重","查看整机资源及推理设备","保存路径、外观与启动偏好","AlphaKeep  ·  留白"];
 readonly string[] glyph=["\uE8A3","\uE740","\uE9D5","\uE896","\uE9D9","\uE713","\uE946"];
 readonly Button go=Btn("开始放大"),pause=Btn("暂停"),cancel=Btn("取消"),retry=Btn("重试失败"),resume=Btn("断点续跑"),dry=Btn("预检");
 readonly DispatcherTimer timer=new(){Interval=TimeSpan.FromSeconds(2)};
 readonly DispatcherTimer saveTimer=new(){Interval=TimeSpan.FromMilliseconds(400)};
 readonly StackPanel controls=new(),right=new();
 readonly Border rightShell=new();
 int page=-1;bool ready,running,connecting,closing,testing;
 string mode="upscale",lastOutput="",device="",downloadText="等待操作";
 JsonElement records;
 string Config=>Path.Combine(home,"settings.json");
 string Str(string key,string fallback="")=>settings[key]?.ToString()??fallback;
 bool Flag(string k)=>settings[k]?.GetValue<bool>()??false;
 void Put(string k,object v){settings[k]=JsonSerializer.SerializeToNode(v);saveTimer.Stop();saveTimer.Start();}
 void Save(){
    saveTimer.Stop();
    Directory.CreateDirectory(home);
    File.WriteAllText(Config+".new",settings.ToJsonString(new JsonSerializerOptions{WriteIndented=true}));
    File.Move(Config+".new",Config,true);
 }
 static SolidColorBrush ColorOf(string s)=>new((Color)ColorConverter.ConvertFromString(s));
 static TextBlock Text(string s,double size=14,bool bold=false,string? color=null){
    var t=new TextBlock{Text=s,FontSize=size,TextWrapping=TextWrapping.Wrap,FontWeight=bold?FontWeights.SemiBold:FontWeights.Normal,VerticalAlignment=VerticalAlignment.Center};
    if(color!=null)t.Foreground=ColorOf(color);
    else t.SetResourceReference(TextBlock.ForegroundProperty,size<14?"Dim":"Ink");
    return t;
 }
 static Button Btn(string label,Action? click=null,bool main=false){
    var b=new Button{Content=label,HorizontalContentAlignment=HorizontalAlignment.Center};
    if(click!=null)b.Click+=(_,_)=>click();
    if(main)Primary(b);
    return b;
 }
 static void Primary(Button b){
    b.Background=ColorOf("#097D70");b.BorderBrush=b.Background;b.Foreground=Brushes.White;b.FontWeight=FontWeights.SemiBold;
 }
 static T Fill<T>(T panel,params UIElement[] list) where T:Panel{foreach(var e in list)panel.Children.Add(e);return panel;}
 static WrapPanel Row(params UIElement[] a)=>Fill(new WrapPanel{VerticalAlignment=VerticalAlignment.Center},a);
 static StackPanel Stack(params UIElement[] a)=>Fill(new StackPanel(),a);
 static DockPanel Line(string label,UIElement field){
    var t=Text(label,13);t.Width=96;
    return Fill(new DockPanel{Margin=new Thickness(0,3,0,3)},t,field);
 }
 static Border Card(string label,params UIElement[] a){
    var body=new StackPanel();
    if(label!=""){var t=Text(label,16,true);t.Margin=new Thickness(0,0,0,12);body.Children.Add(t);}
    Fill(body,a);
    var b=new Border{Child=body,Padding=new Thickness(19,17,15,17),Margin=new Thickness(0,0,0,14),CornerRadius=new CornerRadius(6),BorderThickness=new Thickness(1)};
    b.SetResourceReference(Border.BackgroundProperty,"Paper");b.SetResourceReference(Border.BorderBrushProperty,"Stroke");return b;
 }
 TextBox Field(string k,double width=double.NaN,bool numeric=false,bool real=false){
    var f=new TextBox{Text=Str(k),Width=width};
    f.TextChanged+=(_,_)=>{
      if(!numeric){Put(k,f.Text);return;}
      if(real && double.TryParse(f.Text,NumberStyles.Float,CultureInfo.InvariantCulture,out var d)&&double.IsFinite(d)&&d>=0)Put(k,d);
      else if(int.TryParse(f.Text,out var n)&&n>=0)Put(k,n);
      else{f.BorderBrush=Brushes.OrangeRed;return;}
      f.SetResourceReference(BorderBrushProperty,"Stroke");
    };
    f.LostKeyboardFocus+=(_,_)=>f.Text=Str(k);
    return f;
 }
 TextBox Num(string k,bool real=false)=>Field(k,82,true,real);
 CheckBox Check(string key,string text,Action? changed=null){
    var c=new CheckBox{Content=text,IsChecked=Flag(key)};
    void Update(object sender,RoutedEventArgs e){Put(key,c.IsChecked==true);changed?.Invoke();} c.Checked+=Update;c.Unchecked+=Update;return c;
 }
 ComboBox Select(string key,string choices,Action? change=null){
    var data=choices.Split('|').Select(x=>x.Split('=')).ToArray();
    var box=new ComboBox{ItemsSource=data.Select(x=>x.Last()).ToArray(),SelectedIndex=Math.Max(0,Array.FindIndex(data,x=>x[0]==Str(key)))};
    box.SelectionChanged+=(_,_)=>{
       if(box.SelectedIndex<0)return;
       var val=data[box.SelectedIndex][0];if(int.TryParse(val,out var n))Put(key,n);else Put(key,val);
       change?.Invoke();
    };return box;
 }
 static string? Browse(string initial=""){
    var d=new OpenFolderDialog{Title="选择文件夹"};
    if(Directory.Exists(initial))d.InitialDirectory=initial;
    return d.ShowDialog()==true?d.FolderName:null;
 }
 UIElement Folder(string key,string label){
    var f=Field(key);var b=Btn("浏览",()=>{var path=Browse(f.Text);if(path!=null)f.Text=path;});
    DockPanel.SetDock(b,Dock.Right);
    return Line(label,Fill(new DockPanel(),b,f));
 }
 static void Open(string path){
    if(!Directory.Exists(path)&&!File.Exists(path)){MessageBox.Show("文件或目录尚未创建。");return;}
    Process.Start(new ProcessStartInfo(path){UseShellExecute=true});
 }
 public Studio(string[] args){
    testing=args.Contains("--test");
    home=testing?Path.GetFullPath(args[Array.IndexOf(args,"--test")+1]):Path.Combine(AppContext.BaseDirectory,"data");
    Directory.CreateDirectory(home);
    var legacy=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"AlphaKeep","settings.json");
    if(!testing&&!File.Exists(Path.Combine(home,"settings.json"))&&File.Exists(legacy))
       try{File.Copy(legacy,Path.Combine(home,"settings.json"));}catch{}
    var storage=testing?Path.Combine(home,"data"):home;
    var ioRoot=testing?storage:AppContext.BaseDirectory;
    var defaults=new { @in=Path.Combine(ioRoot,"upscale_input"),@out=Path.Combine(ioRoot,"upscale_output"),c_in=Path.Combine(ioRoot,"compress_input"),c_out=Path.Combine(ioRoot,"compress_output"),storage,
      backend="vosr2",runtime="",models="",upscale=4,low_vram="auto",dit=512,vae=1024,fmt="png",preview=true,clean=true,force=false,keep_loaded=false,align="wavelet",quality=95,mask_blur=0.0,mask_erode=0,max_mb=0.0,c_max_mb=20.0,c_fmt="png",c_keep_alpha=true,c_bg="white",c_qmin=60,theme="light",oom_retry=true,crop_alpha=false,crop_margin=32,recursive=false,c_recursive=false,monitor=false,size_mode="scale",width=2048,height=2048,long_edge=4096,template="{name}_x{scale}",avoid=false,c_avoid=false,flavor=Environment.GetEnvironmentVariable("PATH")?.Split(';').Any(p=>File.Exists(Path.Combine(p,"nvidia-smi.exe")))==true?"cu128":"cpu",source="auto",autostart=true};
    settings=(JsonObject)JsonSerializer.SerializeToNode(defaults)!;
    settings["prefetch"]=true;settings["keep_temp"]=false;
    if(File.Exists(Config))try{foreach(var entry in JsonNode.Parse(File.ReadAllText(Config))!.AsObject())if(settings.ContainsKey(entry.Key))settings[entry.Key]=entry.Value?.DeepClone();}catch{}
    if(!testing){
       var oldStorage=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"AlphaKeep","data");
       if(string.Equals(settings["storage"]?.ToString(),oldStorage,StringComparison.OrdinalIgnoreCase)){
          settings["storage"]=storage;
          foreach(var key in new[]{"in","out","c_in","c_out"}){
             var value=settings[key]?.ToString()??"";
             if(value.StartsWith(oldStorage+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase))
                settings[key]=Path.Combine(storage,value[(oldStorage.Length+1)..]);
          }
       }
    }
    Title="留白  ·  AlphaKeep 2.0";
    Icon=BitmapFrame.Create(new Uri(Path.Combine(Packages.Bin,"icon.ico")));
    Width=Math.Min(1310,SystemParameters.WorkArea.Width*.94);Height=Math.Min(910,SystemParameters.WorkArea.Height*.94);MinWidth=960;MinHeight=640;WindowStartupLocation=WindowStartupLocation.CenterScreen;
    SetResourceReference(StyleProperty,typeof(Window));Theme();Build();
    saveTimer.Tick+=(_,_)=>Save();
    bridge.Received+=evt=>Dispatcher.BeginInvoke(()=>{if(!closing)Receive(evt);});
    bridge.Failure+=message=>Dispatcher.BeginInvoke(()=>{if(!closing)Fail(message);});
    go.Click+=(_,_)=>StartJob();dry.Click+=(_,_)=>StartJob("",true);
    pause.Click+=(_,_)=>Send("pause");cancel.Click+=(_,_)=>Send("cancel");
    retry.Click+=(_,_)=>StartJob("retry");resume.Click+=(_,_)=>StartJob("resume");
    timer.Tick+=(_,_)=>{if(ready&&(Flag("monitor")||page==4))Send("monitor");};
    timer.Start();
    AllowDrop=true;
    DragOver+=(_,e)=>{e.Effects=e.Data.GetDataPresent(DataFormats.FileDrop)?DragDropEffects.Copy:DragDropEffects.None;e.Handled=true;};
    Drop+=(_,e)=>{if(e.Data.GetData(DataFormats.FileDrop) is string[] paths&&!running){
      if(page>1)Navigate(0);AddFiles(paths,"drop");
    }};
    Closing+=(_,e)=>{
       if((running||downloading)&&MessageBox.Show("退出将中断当前操作，可在下次启动后继续。","退出 AlphaKeep",MessageBoxButton.OKCancel)!=MessageBoxResult.OK){e.Cancel=true;return;}
       closing=true;timer.Stop();Save();downloadCancel?.Cancel();bridge.Dispose();
    };
    Loaded+=(_,_)=>{
       Navigate(File.Exists(Path.Combine(Str("runtime"),"python.exe"))?0:3);
       if(testing){SelfTest(args);return;}
       if(Flag("autostart")&&Str("runtime")!="")Connect();
       if(args.Length==3&&args[0]=="--gui"&&File.Exists(args[1])&&File.Exists(args[2]))
          ShowPair(args[1..],"");
    };
 }
 void Theme(){
   bool dark=Str("theme")=="dark";
   foreach(var (k,c) in new[]{("Canvas",dark?"#151B22":"#F2F5F8"),("Paper",dark?"#202831":"#FFFFFF"),("Ink",dark?"#ECF4F8":"#192A3A"),("Dim",dark?"#B2C6D6":"#5A6E81"),("Stroke",dark?"#43505B":"#DCE4EB"),("Teal",dark?"#5FE0C7":"#06796B")})Application.Current.Resources[k]=ColorOf(c);
 }
 void Build(){
    var shell=new DockPanel();
    var mark=new Image{Source=Icon,Width=40,Height=40,Margin=new Thickness(0,0,8,0)};
    var brand=Row(mark,Stack(Text("AlphaKeep",18,true,"#FFFFFF"),Text("留白    /    2.0",11,false,"#96B6C9")));
    brand.Margin=new Thickness(5,8,0,35);
    var sidemenu=new DockPanel();
    engine.Foreground=ColorOf("#B1D3DC");engine.Margin=new Thickness(8,16,5,6);
    var bottom=Stack(Text("   推理引擎",12,true,"#53D5BF"),engine,Btn("连接 / 重启",()=>Connect()));
    DockPanel.SetDock(bottom,Dock.Bottom);Fill(sidemenu,bottom,Stack(brand,nav));
    var side=new Border{Width=194,Padding=new Thickness(15,20,9,22),Background=ColorOf("#122436"),Child=sidemenu};DockPanel.SetDock(side,Dock.Left);
    for(int i=0;i<names.Length;i++){
       int j=i;var btn=Btn(names[i],()=>Navigate(j));
       btn.Padding=new Thickness(13,12,4,12);btn.HorizontalContentAlignment=HorizontalAlignment.Left;
       btn.Content=Row(new TextBlock{FontFamily=new FontFamily("Segoe MDL2 Assets"),Text=glyph[i],FontSize=16,Width=31,VerticalAlignment=VerticalAlignment.Center},new TextBlock{Text=names[i],FontSize=15});
       tabs.Add(btn);nav.Children.Add(btn);
    }
    var zone=new DockPanel{Margin=new Thickness(24,19,18,12)};
    var top=Stack(title,sub);sub.Margin=new Thickness(0,5,0,0);top.Margin=new Thickness(0,0,0,17);DockPanel.SetDock(top,Dock.Top);
    var footer=new DockPanel();
    details.MaxHeight=42;details.TextTrimming=TextTrimming.CharacterEllipsis;
    status.MaxHeight=50;status.TextTrimming=TextTrimming.CharacterEllipsis;
    Primary(go);go.MinWidth=105;
    var ops=Row(dry,resume,retry,pause,cancel,go);ops.Margin=new Thickness(15,0,0,0);ops.MaxWidth=460;DockPanel.SetDock(ops,Dock.Right);
    Fill(footer,ops,Stack(status,bar,details));
    var foot=Card("",footer);foot.Margin=new Thickness(0,9,0,0);DockPanel.SetDock(foot,Dock.Bottom);
    scroller.Content=content;
    var main=new DockPanel();
    rightShell.Width=315;rightShell.Margin=new Thickness(15,0,0,0);
    rightShell.Child=new ScrollViewer{Content=right,VerticalScrollBarVisibility=ScrollBarVisibility.Auto};DockPanel.SetDock(rightShell,Dock.Right);
    Fill(main,rightShell,scroller);Fill(zone,top,foot,main);Fill(shell,side,zone);Content=shell;
    SizeChanged+=(_,_)=>rightShell.Width=ActualWidth<1110?260:315;
 }
 void Navigate(int index){
   page=index;
   if(index<2)mode=index==0?"upscale":"compress";
   for(int i=0;i<tabs.Count;i++){
     var b=tabs[i]; b.Background=i==index?ColorOf("#224357"):Brushes.Transparent;
     b.BorderBrush=Brushes.Transparent;b.Foreground=ColorOf(i==index?"#62E4C7":"#C2D3E1");
   }
   title.Text=names[index];sub.Text=desc[index];content.Children.Clear();right.Children.Clear();controls.Children.Clear();
   rightShell.Visibility=index<2?Visibility.Visible:Visibility.Collapsed;
   // Detach shared panels before rebuilding a page.
   foreach(var el in new FrameworkElement[]{past,log,queueTitle,queueBox,gallery,meter,controls,downloadLabel,downloadBar})
      if(el.Parent is Panel parent)parent.Children.Remove(el);
   if(index<2)Workspace(index==1);
    if(index==2)Fill(content,Card("运行日志",log,Row(Btn("打开日志目录",()=>Open(Path.Combine(home,"cache"))),Btn("打开本次输出",()=>Open(lastOutput)))),Card("结果预览  ·  点击查看对比",gallery),Card("历史记录",past));
   if(index==3)Manager();
   if(index==4)Fill(content,Card("设备",Text(device==""?"连接推理引擎后查看设备":device,18,true),Check("monitor","在工作区显示实时资源"),meter,Text("每两秒刷新整机显存和物理内存占用。",13)));
   if(index==5)Preferences();
   if(index==6)Fill(content,Card("AlphaKeep   /   留白",Text("2.0.7   ·   Windows x64 本地版",17,true),Text("透明素材超分辨率与批量压缩。图像在本机处理，连接公开下载源时只请求组件文件。",14),Row(Btn("许可与来源",()=>Open(Path.Combine(Packages.Bin,"NOTICE.txt"))),Btn("检查本地安装包",LocalUpdate))));
   scroller.ScrollToTop();Refresh();
 }
 void Refresh(){
    controls.IsEnabled=!running;
    pause.IsEnabled=cancel.IsEnabled=running;
    go.IsEnabled=!running&&!downloading&&!connecting;
    go.Content=mode=="compress"?"开始压缩":"开始放大";
    go.Visibility=page<2?Visibility.Visible:Visibility.Collapsed;
    dry.Visibility=page==0?Visibility.Visible:Visibility.Collapsed;dry.IsEnabled=go.IsEnabled;
    int pending=0,failed=0;
    if(records.ValueKind==JsonValueKind.Object&&records.TryGetProperty(mode,out var rec)){
       pending=rec.GetProperty("pending").GetInt32();failed=rec.GetProperty("failed").GetInt32();
    }
    resume.Content="续跑 "+pending;retry.Content="重试 "+failed;
    resume.Visibility=pending>0&&page<2&&!running?Visibility.Visible:Visibility.Collapsed;
    retry.Visibility=failed>0&&page<2&&!running?Visibility.Visible:Visibility.Collapsed;
    pause.Content=running?pause.Content:"暂停";
    if(page<=1)meter.Visibility=Flag("monitor")?Visibility.Visible:Visibility.Collapsed;else meter.Visibility=Visibility.Visible;
 }
}


