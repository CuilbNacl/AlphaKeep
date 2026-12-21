namespace AlphaKeep;
public static class Maintenance {
 public static string Home {get;internal set;}=Path.Combine(AppContext.BaseDirectory,"data");
 static string LegacyHome=>Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"AlphaKeep");
 public static string OwnerFile=>Path.Combine(Home,"managed.json");
 static JsonObject Read()=>File.Exists(OwnerFile)?JsonNode.Parse(File.ReadAllText(OwnerFile))!.AsObject():new JsonObject();
 static void Save(JsonObject owners){
    if(owners.Count==0){File.Delete(OwnerFile);return;}
    Directory.CreateDirectory(Home);
    File.WriteAllText(OwnerFile+".new",owners.ToJsonString());
    File.Move(OwnerFile+".new",OwnerFile,true);
 }
 public static void Track(string path,string type){
    var owners=Read();
    if(type.Contains(':'))path=Path.Combine(path,type.Split(':',2)[1]);
    owners[Path.GetFullPath(path)]=type;
    Save(owners);
 }
 static bool Under(string file,string folder)=>file.StartsWith(Path.TrimEndingDirectorySeparator(Path.GetFullPath(folder))+"\\",StringComparison.OrdinalIgnoreCase);
 public static bool Owns(string path)=>Read().Any(e=>e.Value?.ToString()=="models"&&e.Key.Equals(Path.GetFullPath(path),StringComparison.OrdinalIgnoreCase)||e.Value!.ToString().StartsWith("model:")&&Under(e.Key,path));
 public static void Show(){
   if(!Directory.Exists(Home)&&!Directory.Exists(LegacyHome))return;
   var win=new Window{Title="AlphaKeep · 卸载数据选项",Width=540,MinHeight=420,SizeToContent=SizeToContent.Height,ResizeMode=ResizeMode.NoResize,WindowStartupLocation=WindowStartupLocation.CenterScreen};
   var box=new StackPanel{Margin=new Thickness(25,22,25,26)};
   var models=new CheckBox{Content="删除本应用下载的模型（VOSR2 / DAT2 / Real-ESRGAN）"};
   var runtime=new CheckBox{Content="删除 AlphaKeep 自带 Python、PyTorch 和 CUDA 运行环境"};
   var config=new CheckBox{Content="删除设置、记录、日志和预览缓存（data 目录）"};
   var selectAll=new CheckBox{Content="全选以上三项（彻底清理，不留残留）",FontWeight=FontWeights.SemiBold,Margin=new Thickness(0,4,0,6)};
   var confirm=new Button{Content="删除勾选项并继续卸载",IsEnabled=false,Margin=new Thickness(0,8,0,2)};
   var keep=new Button{Content="全部保留，继续卸载",IsDefault=true,IsCancel=true,Margin=new Thickness(0,12,0,0)};
   box.Children.Add(new TextBlock{Text="默认只卸载主程序",FontWeight=FontWeights.SemiBold,FontSize=20,Margin=new Thickness(0,0,0,8)});
   box.Children.Add(new TextBlock{Text="只清理 AlphaKeep 自己登记的文件。系统已有 Python、CUDA、驱动和用户图片不会被删除。\n数据目录："+Home,TextWrapping=TextWrapping.Wrap,Margin=new Thickness(0,0,0,10)});
   bool syncing=false;
   void RefreshButtons()=>confirm.IsEnabled=models.IsChecked==true||runtime.IsChecked==true||config.IsChecked==true;
   selectAll.Checked+=(_,_)=>{if(syncing)return;syncing=true;models.IsChecked=runtime.IsChecked=config.IsChecked=true;syncing=false;RefreshButtons();};
   selectAll.Unchecked+=(_,_)=>{if(syncing)return;syncing=true;models.IsChecked=runtime.IsChecked=config.IsChecked=false;syncing=false;RefreshButtons();};
   box.Children.Add(selectAll);
   foreach(var option in new[]{models,runtime,config}){
     void Update(object sender,RoutedEventArgs args){
       if(syncing)return;
       syncing=true;selectAll.IsChecked=models.IsChecked==true&&runtime.IsChecked==true&&config.IsChecked==true;syncing=false;
       RefreshButtons();
     }
     option.Checked+=Update;option.Unchecked+=Update;
     box.Children.Add(option);
   }
   bool cleaning=false;
   win.Closing+=(_,e)=>{if(cleaning)e.Cancel=true;};
   keep.Click+=(_,_)=>win.Close();
   confirm.Click+=async(_,_)=>{
     if(MessageBox.Show("确认删除所选数据？操作无法撤销。","AlphaKeep",MessageBoxButton.YesNo,MessageBoxImage.Warning,MessageBoxResult.No)!=MessageBoxResult.Yes)return;
     bool m=models.IsChecked==true,r=runtime.IsChecked==true,c=config.IsChecked==true;
     cleaning=true;box.IsEnabled=false;win.Title="正在清理已勾选的数据…";
     try{var report=await Task.Run(()=>Clean(m,r,c));if(report!="")MessageBox.Show(report);}
     catch(Exception ex){MessageBox.Show("部分文件保留在原处。\n"+ex.Message);}
     finally{cleaning=false;}
     win.Close();
   };
   box.Children.Add(keep);box.Children.Add(confirm);win.Content=box;win.ShowDialog();
 }
 static bool Safe(string file){
    if(File.Exists(file)&&new FileInfo(file).LinkTarget!=null)return false;
    for(var d=new DirectoryInfo(Path.GetDirectoryName(file)!);d!=null;d=d.Parent)
       if(d.LinkTarget!=null)return false;
    return true;
 }
 internal static string Clean(bool models,bool runtime,bool config,string? only=null){
    var owners=Read();
    int kept=0;
    var dirs=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    void Remove(string path,string? hash=null){
       if(!File.Exists(path))return;
       if(!Safe(path)){kept++;return;}
       if(hash!=null){
          using var stream=File.OpenRead(path);
          if(!Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(stream)).Equals(hash,StringComparison.OrdinalIgnoreCase)){kept++;return;}
       }
       File.Delete(path);
    }
    void PartFile(string root,Part part,bool partial){
       string file=Path.GetFullPath(Path.Combine(root,part.name));
       if(!Under(file,root))throw new InvalidDataException(part.name);
       Remove(file,part.hash);
       if(partial)Remove(file+".part");
       for(var dir=Path.GetDirectoryName(file)!;Under(dir,root);dir=Path.GetDirectoryName(dir)!)dirs.Add(dir);
       dirs.Add(root);
    }
    var parts=Packages.List("models").Concat(Packages.List("dat2")).Concat(Packages.List("realesrgan")).ToArray();
    var packages=Packages.List("cpu").Concat(Packages.List("cu128")).ToArray();
    foreach(var entry in owners.ToArray()){
       var key=entry.Key;var type=entry.Value!.ToString();
       if(only!=null&&!Under(key,only)&&!key.Equals(Path.GetFullPath(only),StringComparison.OrdinalIgnoreCase))continue;
       var dir=new DirectoryInfo(key);
       if(models&&type=="models"&&dir.Name=="models"){
          foreach(var part in parts)PartFile(key,part,false);
       }else if((models&&type.StartsWith("model:"))||(runtime&&type.StartsWith("package:"))){
          var model=type.StartsWith("model:");
          var name=type.Split(':',2)[1];
          var part=(model?parts:packages).FirstOrDefault(p=>p.name==name);
          if(part==null)continue;
          var root=key;
          foreach(var _ in part.name.Split('/','\\'))root=Path.GetDirectoryName(root)!;
          if(Path.GetFileName(root)!=(model?"models":"packages")||Path.GetFullPath(Path.Combine(root,part.name))!=key)continue;
          PartFile(root,part,true);
       }else if(runtime&&type is "cu128" or "cpu"&&dir.Name.StartsWith("runtime-"+type+"-")&&dir.Parent!=null){
          var marker=Path.Combine(key,".alphakeep-runtime");
          if(dir.Exists){
             if(!Safe(marker)||!File.Exists(marker)||File.ReadAllText(marker)!=type){kept++;continue;}
             foreach(var item in Packages.Inventory(type)){
                var path=Path.GetFullPath(Path.Combine(key,item.Key));
                if(!Under(path,key))throw new InvalidDataException(item.Key);
                Remove(path,item.Value);
                for(var d=Path.GetDirectoryName(path)!;Under(d,key);d=Path.GetDirectoryName(d)!)dirs.Add(d);
             }
             Remove(marker);dirs.Add(key);
          }
          var cache=Path.Combine(dir.Parent.FullName,"packages");
          foreach(var part in Packages.List(type))PartFile(cache,part,true);
       }else continue;
       owners.Remove(key);
    }
    Save(owners);
    if(config){
       foreach(string name in new[]{"settings.json","settings.json.new","upscale.jsonl","compress.jsonl","history.db","history.db-wal","history.db-shm","history.db-journal","engine.log","managed.json.new"})Remove(Path.Combine(Home,name));
       foreach(string name in new[]{"cache","cli-cache"}){
          var root=Path.Combine(Home,name);
          if(!Directory.Exists(root)||!Safe(Path.Combine(root,"check")))continue;
          var opts=new EnumerationOptions{RecurseSubdirectories=true,AttributesToSkip=FileAttributes.ReparsePoint,IgnoreInaccessible=false};
          foreach(var path in Directory.EnumerateFiles(root,"*",opts)){
             var rel=Path.GetRelativePath(root,path).Replace('\\','/');
             if(System.Text.RegularExpressions.Regex.IsMatch(rel,@"^((pair-[\w-]+/)?(view|full)-[01]\.png|_日志\.txt|_预览/([\w-]+/)*[^/]+_预览(_边缘)?\.png|proof/[a-f0-9]{64}\.json|_工作文件/(.*/)?[^/]+\.(rgb|alpha)\.png)$"))Remove(path);
          }
          foreach(var path in Directory.EnumerateDirectories(root,"*",opts))
             if(System.Text.RegularExpressions.Regex.IsMatch(Path.GetRelativePath(root,path),@"^(_预览|_工作文件|proof|pair-[\w-]+)(\\|$)"))dirs.Add(path);
          dirs.Add(root);
       }
       dirs.Add(Home);
       if(only==null&&!Path.GetFullPath(Home).Equals(Path.GetFullPath(LegacyHome),StringComparison.OrdinalIgnoreCase)){
          dirs.Add(Path.Combine(LegacyHome,"data"));
          dirs.Add(LegacyHome);
       }
    }
    foreach(var path in dirs.OrderByDescending(d=>d.Length))
       if(Directory.Exists(path)&&Safe(Path.Combine(path,"check"))&&!Directory.EnumerateFileSystemEntries(path).Any())Directory.Delete(path);
    return kept==0?"":$"保留了 {kept} 项已修改或无法核实的文件。";
 }
}
