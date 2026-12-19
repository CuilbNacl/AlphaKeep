namespace AlphaKeep;
public partial class Studio {
 int stage;
 string testLog=>Path.Combine(home,"result.txt");
 void Note(string text)=>File.AppendAllText(testLog,DateTime.Now+" "+text+"\n");
 void TestFail(string message){Note("FAIL "+message);running=false;Application.Current.Shutdown(1);}
 void Shot(string file){
    UpdateLayout();var image=new RenderTargetBitmap((int)ActualWidth,(int)ActualHeight,96,96,PixelFormats.Pbgra32);
    image.Render(this);var enc=new PngBitmapEncoder();enc.Frames.Add(BitmapFrame.Create(image));using var f=File.Create(Path.Combine(home,file));enc.Save(f);
 }
 async void SelfTest(string[] args){
   try{
     if(args.Length!=4||!File.Exists(Path.Combine(home,"test-only")))throw new Exception("Invalid isolated test directory");
     if(args[2]=="theme"){
        Navigate(5);UpdateLayout();
        ComboBox Find(DependencyObject node){
           if(node is ComboBox box)return box;
           for(int i=0;i<VisualTreeHelper.GetChildrenCount(node);i++){var found=Find(VisualTreeHelper.GetChild(node,i));if(found!=null)return found;}return null!;
        }
        var choice=Find(content);
        foreach(var i in new[]{1,0}){
          choice.SelectedIndex=i;await Task.Delay(120);UpdateLayout();
          if(Background!=Application.Current.Resources["Canvas"])throw new Exception("Window background mismatch");
          choice.Focus();choice.IsDropDownOpen=true;await Task.Delay(100);
          var item=(ComboBoxItem)choice.ItemContainerGenerator.ContainerFromIndex(i);
          if(item==null||!item.IsVisible||item.Foreground!=Application.Current.Resources["Teal"])throw new Exception("Dropdown theme mismatch");
          var key=new KeyEventArgs(Keyboard.PrimaryDevice,PresentationSource.FromVisual(choice),Environment.TickCount,Key.Escape){RoutedEvent=Keyboard.KeyDownEvent};choice.RaiseEvent(key);
          if(choice.IsDropDownOpen)throw new Exception("Escape failed");
          Shot(i==1?"dark.png":"light.png");
        }
        Note("PASS light/dark, selected item and Escape");closing=true;Application.Current.Shutdown(0);return;
     }
     if(args[2]=="preview-only"){
        TestPreview(JsonSerializer.Deserialize<string[]>(File.ReadAllText(Path.Combine(home,"pair.json")))!);
        return;
     }
     Navigate(3);Shot("components.png");
     for(int i=0;i<7;i++)Navigate(i);
     Put("runtime",args[2]);Put("models",args[3]);Put("in",Path.Combine(home,"input"));Put("out",Path.Combine(home,"output"));Put("upscale",2);Put("crop_alpha",true);Put("preview",true);
     Put("c_in",Str("in"));Put("c_out",Path.Combine(home,"compressed"));Put("c_fmt","webp");
     Put("force",true);Put("avoid",false);Put("low_vram","off");Put("dit",256);Put("vae",384);Put("mask_blur",0);
     Navigate(0);Shot("studio.png");Note("UI ready");Navigate(3);
     Transfer("both",args[2],args[3]);
     await Task.Delay(TimeSpan.FromMinutes(5));if(!closing)TestFail("timeout");
   }catch(Exception ex){TestFail(ex.ToString());}
 }
 async void TestNext(JsonElement state=default){
    try{
       Note("stage "+stage+" "+device);
       if(stage>0){Note(state.ToString());if(!state.GetProperty("result").TryGetProperty("ok",out var count)||count.GetInt32()!=1)throw new Exception("Job failed");}
       switch(stage++){
         case 0:
            var pair=Path.Combine(home,"pair.json");
            if(File.Exists(pair)){
               await bridge.Send(new{op="preview",paths=JsonSerializer.Deserialize<string[]>(File.ReadAllText(pair))});
               break;
            }
            Navigate(1);StartJob();break;
         case 1:Navigate(0);StartJob();break;
         case 2:
            Navigate(2);Shot("results.png");
            var pv=state.GetProperty("previews")[0];
            await bridge.Send(new{op="preview",paths=new[]{pv.GetProperty("orig_path").ToString(),pv.GetProperty("final_path").ToString()}});
            break;
       }
    }catch(Exception e){TestFail(e.ToString());}
 }
 async void TestPreview(string[] paths){
   try{
     var viewer=await CompareWindow.Create(paths);viewer.Show();viewer.UpdateLayout();
     var view=viewer.Surface;
     var a=view.original;var b=view.output;
     Note($"source={a.PixelWidth}x{a.PixelHeight}, result={b.PixelWidth}x{b.PixelHeight}");
     if(Math.Max(b.Overview.PixelWidth,b.Overview.PixelHeight)>1600)throw new Exception("Oversized overview");
     byte[] Render(double split){
        view.Slide(split*view.ActualWidth);viewer.UpdateLayout();
        var bmp=new RenderTargetBitmap((int)view.ActualWidth,(int)view.ActualHeight,96,96,PixelFormats.Pbgra32);
        bmp.Render(view);
        byte[] data=new byte[bmp.PixelWidth*bmp.PixelHeight*4];bmp.CopyPixels(data,bmp.PixelWidth*4,0);
        return data;
     }
     foreach(bool native in new[]{false,true}){
        if(native)view.Native();
        await view.DetailReady;
        if(native&&b.PixelWidth>1600&&!view.HasDetail)throw new Exception("Full image missing");
        Note($"detail={view.HasDetail} overview={b.Overview.PixelWidth} peak={Process.GetCurrentProcess().PeakWorkingSet64/1048576} MiB");
        var original=Render(1);var result=Render(0);var mixed=Render(.5);
        if(original.SequenceEqual(result))throw new Exception("Identical preview");
        int width=(int)view.ActualWidth;
        int maxDiff=0,differing=0,visible=0;
        for(int i=0;i<mixed.Length;i+=4){
           int x=i/4%width;
           if(Math.Abs(x-width/2)<4)continue;
           var expected=x<width/2?original:result;
           int diff=0;
           for(int j=0;j<4;j++)diff=Math.Max(diff,Math.Abs(mixed[i+j]-expected[i+j]));
           if(diff>0)differing++;
           if(diff>2)visible++;
           maxDiff=Math.Max(diff,maxDiff);
        }
        Note($"split pixels {mixed.Length/4}, different {differing}, >2 {visible}, max delta {maxDiff}");
        if(visible>0)throw new Exception("Incorrect split");
        Note($"PASS split, physical zoom {view.Pixels:F3}");
     }
     viewer.Close();
     Note("PASS");closing=true;bridge.Dispose();Application.Current.Shutdown(0);
   }catch(Exception ex){TestFail(ex.ToString());}
 }
}
