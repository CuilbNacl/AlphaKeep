global using System.Windows;
global using System.Windows.Controls;
global using System.Windows.Media;
global using System.Windows.Media.Imaging;
global using System.Windows.Input;
global using System.Text.Json.Nodes;
global using Microsoft.Win32;

namespace AlphaKeep;
public partial class App:Application {
 Mutex? single;
 protected override void OnStartup(StartupEventArgs e){
   base.OnStartup(e);
   if(e.Args.SequenceEqual(new[]{"--maintenance"})){Maintenance.Show();Shutdown();return;}
   if(e.Args.Length>0&&e.Args[0]!="--test"&&e.Args[0]!="--gui"){
      RunCli(e.Args);return;
   }
   single=new Mutex(true,"Local\\AlphaKeepDesktop2"+(e.Args.Contains("--test")?"Test":""),out var first);
   if(!first){MessageBox.Show("AlphaKeep 已在运行。");Shutdown();return;}
   DispatcherUnhandledException+=(_,x)=>{x.Handled=true;if(e.Args.Contains("--test")){File.AppendAllText(Path.Combine(e.Args[1],"result.txt"),x.Exception.ToString());Shutdown(1);}else MessageBox.Show(x.Exception.Message,"AlphaKeep");};
   var win=new Studio(e.Args); MainWindow=win;win.Show();
 }
 void RunCli(string[] args){
    try{
      var home=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"AlphaKeep");
      var cfg=JsonNode.Parse(File.ReadAllText(Path.Combine(home,"settings.json")))!;
      var si=new ProcessStartInfo(Path.Combine(cfg["runtime"]!.ToString(),"python.exe")){UseShellExecute=false,RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8,CreateNoWindow=true};
      foreach(var arg in new[]{"-IB","-X","utf8",Path.Combine(Packages.Bin,"engine","cli.py"),home}.Concat(args))si.ArgumentList.Add(arg);
      Console.OutputEncoding=new UTF8Encoding(false);
      using var p=Process.Start(si)!;
      p.OutputDataReceived+=(_,ev)=>{if(ev.Data!=null)Console.WriteLine(ev.Data);};
      p.ErrorDataReceived+=(_,ev)=>{if(ev.Data!=null)Console.Error.WriteLine(ev.Data);};
      p.BeginOutputReadLine();p.BeginErrorReadLine();p.WaitForExit();Shutdown(p.ExitCode);
    }catch(Exception ex){Console.Error.WriteLine("请先在组件管理配置环境。"+ex.Message);Shutdown(2);}
 }
}

