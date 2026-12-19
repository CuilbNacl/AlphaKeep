namespace AlphaKeep;
public record PreviewImage(string FileName,int PixelWidth,int PixelHeight,BitmapSource Overview){
 public static PreviewImage Read(string path){
    using var stream=File.OpenRead(path);
    var frame=BitmapDecoder.Create(stream,BitmapCreateOptions.DelayCreation,BitmapCacheOption.None).Frames[0];
    int w=frame.PixelWidth,h=frame.PixelHeight;
    return new(path,w,h,CompareWindow.Load(path,1600,new Int32Rect(0,0,w,h)));
 }
}
public class CompareWindow:Window {
 public static BitmapImage Load(string path,int width,Int32Rect rect=default){
   using var stream=File.OpenRead(path);
   var img=new BitmapImage();img.BeginInit();img.CacheOption=BitmapCacheOption.OnLoad;img.StreamSource=stream;
   if(rect.IsEmpty)img.DecodePixelWidth=width;
   else{
      img.SourceRect=rect;
      if(Math.Max(rect.Width,rect.Height)>width){
         if(rect.Width>=rect.Height)img.DecodePixelWidth=width;else img.DecodePixelHeight=width;
      }
   }
   img.EndInit();img.Freeze();return img;
 }
 public ComparisonSurface Surface {get;}
 public static async Task<CompareWindow> Create(string[] paths){
    var images=await Task.Run(()=>paths.Select(PreviewImage.Read).ToArray());
    return new CompareWindow(images[0],images[1]);
 }
 CompareWindow(PreviewImage a,PreviewImage b){
    SetResourceReference(StyleProperty,typeof(Window));Title="原图与成品对比";Width=1080;Height=805;WindowStartupLocation=WindowStartupLocation.CenterOwner;
    var root=new DockPanel{Margin=new Thickness(16)};
    var tools=new WrapPanel();
    var slider=new Slider{Minimum=0,Maximum=1,Value=.5,Width=170,VerticalAlignment=VerticalAlignment.Center,IsMoveToPointEnabled=true,IsDirectionReversed=true};

    var grid=Surface=new ComparisonSurface(a,b);
    var info=new TextBlock{Margin=new Thickness(4,7,4,12),TextWrapping=TextWrapping.Wrap};
    grid.Changed=()=>{
       slider.Value=grid.Split;
       string mode=grid.Split==0?"仅成品":grid.Split==1?"仅原图":"左侧原图  /  右侧成品";
       info.Text=$"{mode}     ·     原图 {a.PixelWidth}×{a.PixelHeight}    →    成品 {b.PixelWidth}×{b.PixelHeight}     ·     成品缩放 {grid.Pixels:P0}     ·     滚轮缩放，右键拖动平移";
    };
    grid.Error=message=>info.Text="高清预览加载失败，当前显示缩略图。"+message;
    Closed+=(_,_)=>grid.Stop();
    slider.ValueChanged+=(_,_)=>{grid.Split=slider.Value;grid.Changed?.Invoke();grid.InvalidateVisual();};
    void Tool(string label,Action action){var b=new Button{Content=label};b.Click+=(_,_)=>action();tools.Children.Add(b);}
    var pattern=new DrawingGroup();
    using(var dc=pattern.Open()){
       dc.DrawRectangle(Brushes.WhiteSmoke,null,new Rect(0,0,24,24));
       dc.DrawRectangle(Brushes.LightGray,null,new Rect(0,0,12,12));dc.DrawRectangle(Brushes.LightGray,null,new Rect(12,12,12,12));
    }
    var checker=new DrawingBrush(pattern){TileMode=TileMode.Tile,ViewportUnits=BrushMappingMode.Absolute,Viewport=new Rect(0,0,24,24)};
    grid.CanvasBrush=checker;
    Tool("原图",()=>slider.Value=1);tools.Children.Add(slider);Tool("成品",()=>slider.Value=0);
    Tool("对半",()=>slider.Value=.5);Tool("成品 100%",()=>{slider.Value=0;grid.Native();});Tool("适应窗口",grid.Fit);
    void Bg(Brush brush){grid.CanvasBrush=brush;grid.InvalidateVisual();} Tool("棋盘格",()=>Bg(checker));Tool("白底",()=>Bg(Brushes.White));Tool("黑底",()=>Bg(Brushes.Black));
    Tool("重置",()=>{grid.Fit();slider.Value=.5;});
    DockPanel.SetDock(tools,Dock.Top);root.Children.Add(tools);DockPanel.SetDock(info,Dock.Top);root.Children.Add(info);root.Children.Add(grid);Content=root;
    KeyDown+=(_,e)=>{if(e.Key==Key.Escape)Close();};
 }
}

