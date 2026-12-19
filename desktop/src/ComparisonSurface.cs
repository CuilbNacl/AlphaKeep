namespace AlphaKeep;

// Both sides share the same viewport and transformation. Clip in screen coordinates
// before painting either bitmap, so alpha on one side cannot expose the other side.
public sealed class ComparisonSurface:FrameworkElement {
 public readonly PreviewImage original,output;
 record Tile(BitmapSource Image,Rect Target);
 Tile? before,after;
 readonly SemaphoreSlim reader=new(1);
 CancellationTokenSource? pending;
 public Task DetailReady {get;private set;}=Task.CompletedTask;
 public Action<string>? Error;
 public bool HasDetail=>after!=null;
 public void Stop()=>pending?.Cancel();
 async Task Detail(Rect target){
    Stop();before=after=null;
    var source=pending=new CancellationTokenSource();
    var token=source.Token;
    double width=ActualWidth,height=ActualHeight,dpi=Dpi;
    Tile? Read(PreviewImage image){
       token.ThrowIfCancellationRequested();
       if(image.PixelWidth==image.Overview.PixelWidth&&image.PixelHeight==image.Overview.PixelHeight||
          target.Width*dpi<=image.Overview.PixelWidth&&target.Height*dpi<=image.Overview.PixelHeight)return null;
       double sx=target.Width/image.PixelWidth,sy=target.Height/image.PixelHeight;
       int l=Math.Max(0,(int)Math.Floor(-target.X/sx)-2),t=Math.Max(0,(int)Math.Floor(-target.Y/sy)-2);
       int r=Math.Min(image.PixelWidth,(int)Math.Ceiling((width-target.X)/sx)+2);
       int b=Math.Min(image.PixelHeight,(int)Math.Ceiling((height-target.Y)/sy)+2);
       var rect=new Int32Rect(l,t,r-l,b-t);
       var bitmap=CompareWindow.Load(image.FileName,Math.Max(2400,(int)Math.Ceiling(Math.Max(width,height)*dpi)+8),rect);
       return new(bitmap,new Rect(target.X+l*sx,target.Y+t*sy,rect.Width*sx,rect.Height*sy));
    }
    try{
       await Task.Delay(75,token);
       await reader.WaitAsync(token);
       try{
          var pair=await Task.Run(()=>(Read(original),Read(output)),token);
          token.ThrowIfCancellationRequested();
          (before,after)=pair;InvalidateVisual();
       }finally{reader.Release();}
    }catch(OperationCanceledException){}catch(Exception ex){if(!token.IsCancellationRequested)Error?.Invoke(ex.Message);}
    finally{if(pending==source)pending=null;source.Dispose();}
 }
 Rect Destination=>new Rect(Math.Round(x*Dpi)/Dpi,Math.Round(y*Dpi)/Dpi,output.PixelWidth*Pixels/Dpi,output.PixelHeight*Pixels/Dpi);
 readonly Pen divider=new(Brushes.Turquoise,2);
 public Brush CanvasBrush=Brushes.DimGray;
 public double Split=.5;
 public double Pixels {get;private set;}
 public Action? Changed;
 double x,y;
 bool fit=true,panning;
 Point previous;
 double Dpi=>VisualTreeHelper.GetDpi(this).DpiScaleX;
 double FitRatio=>Math.Min(ActualWidth/output.PixelWidth,ActualHeight/output.PixelHeight)*Dpi;
 public ComparisonSurface(PreviewImage a,PreviewImage b){
    original=a;output=b;ClipToBounds=true;
    SizeChanged+=(_,_)=>{if(fit)Fit();else Position();};
    MouseWheel+=(_,e)=>{
       var cursor=e.GetPosition(this);
       Zoom(Pixels*(e.Delta>0?1.25:.8),cursor);
       e.Handled=true;
    };
    MouseDown+=(_,e)=>{
       previous=e.GetPosition(this);panning=e.ChangedButton!=MouseButton.Left;
       CaptureMouse();if(!panning)Slide(previous.X);
    };
    MouseMove+=(_,e)=>{
       if(!IsMouseCaptured)return;
       var point=e.GetPosition(this);
       if(panning){x+=point.X-previous.X;y+=point.Y-previous.Y;Position();}
       else Slide(point.X);
       previous=point;
    };
    MouseUp+=(_,_)=>ReleaseMouseCapture();
 }
 public void Slide(double px){
    Split=Math.Clamp(px/Math.Max(1,ActualWidth),0,1);Changed?.Invoke();InvalidateVisual();
 }
 public void Fit(){
    if(ActualWidth<=0||ActualHeight<=0)return;
    fit=true;Pixels=FitRatio;Position();
 }
 public void Native()=>Zoom(1,new Point(ActualWidth/2,ActualHeight/2));
 void Zoom(double ratio,Point anchor){
    if(Pixels<=0)return;
    fit=false;
    var next=Math.Clamp(ratio,Math.Min(.01,FitRatio),Math.Max(32,FitRatio));
    x=anchor.X+(x-anchor.X)*next/Pixels;y=anchor.Y+(y-anchor.Y)*next/Pixels;
    Pixels=next;Position();
 }
 void Position(){
    double w=output.PixelWidth*Pixels/Dpi,h=output.PixelHeight*Pixels/Dpi;
    x=w<=ActualWidth?(ActualWidth-w)/2:Math.Clamp(x,ActualWidth-w,0);
    y=h<=ActualHeight?(ActualHeight-h)/2:Math.Clamp(y,ActualHeight-h,0);
    DetailReady=Detail(Destination);
    RenderOptions.SetBitmapScalingMode(this,Pixels>=1?BitmapScalingMode.NearestNeighbor:BitmapScalingMode.HighQuality);
    Changed?.Invoke();InvalidateVisual();
 }
 protected override void OnRender(DrawingContext dc){
    double width=ActualWidth,height=ActualHeight,boundary=width*Split;
    dc.DrawRectangle(CanvasBrush,null,new Rect(0,0,width,height));
    var dest=Destination;
    void Side(PreviewImage image,Tile? tile,double left,double right){
        if(right<=left)return;
        dc.PushClip(new RectangleGeometry(new Rect(left,0,right-left,height)));
        dc.DrawImage(tile?.Image??image.Overview,tile?.Target??dest);
        dc.Pop();
    }
    Side(original,before,0,boundary);Side(output,after,boundary,width);
    if(Split>0&&Split<1)dc.DrawLine(divider,new Point(boundary,0),new Point(boundary,height));
 }
}
