// The editor delegate and drawing context live entirely on the Cocoa main thread.
// A scene is immutable between updates. No calls into the sequencer from Draw().
#import <Cocoa/Cocoa.h>
#include "IGraphicsMac.h"
#include "IGraphicsEditorDelegate.h"
#include "IControl.h"
#include <deque>
using namespace iplug;
using namespace iplug::igraphics;

namespace {
using Map = NSDictionary *;
using List = NSArray *;
using Str = NSString *;
using Box = IRECT;
using Color = IColor;
float n(id x) { return [x floatValue]; }
Color rgb(int x) { return {255,(x>>16)&255,(x>>8)&255,x&255}; }
Color hex(Str x) { return x.length ? rgb(strtol(x.UTF8String+1,nullptr,16)) : rgb(0x526862); }
Color tint(Color a,Color b,float t) {
  return {255,int(a.R+(b.R-a.R)*t),int(a.G+(b.G-a.G)*t),int(a.B+(b.B-a.B)*t)};
}
const auto lime=rgb(0xdcf69b), white=rgb(0xf1f6f2), grey=rgb(0xb0bfbd), bg=rgb(0x151a1c);
void text(IGraphics& g, Box b, Str word, float size, Color c, bool mono=false, bool left=false) {
  if (!word.length || b.W()<6 || b.H()<7) return;
  if ([word rangeOfCharacterFromSet:[NSCharacterSet characterSetWithCharactersInString:@"←↑→↓♪♭♯●■"]].location!=NSNotFound)
    mono=true;
  size=std::min(size,b.H());
  int count=int(b.W()/(size*(mono?.61f:.57f)));
  if (count<1) return;
  if(mono && word.length<=4 && b.W()>=12) size=std::min(size,b.W()/(.62f*word.length));
  count=int(b.W()/(size*(mono?.61f:.57f)));
  if (int(word.length)>count) {
    auto range=[word rangeOfComposedCharacterSequencesForRange:NSMakeRange(0,count-1)];
    word=[[word substringWithRange:range] stringByAppendingString:@"…"];
  }
  IText style(size,c,mono?"code":"ui",left?EAlign::Near:EAlign::Center);
  g.PathClipRegion(b.Intersect(g.GetBounds()));
  g.DrawText(style,word.UTF8String,b);
  g.PathClipRegion(g.GetBounds());
}
struct Action { int kind; float x,y; int flag; };
class Surface final : public IControl {
public:
  Surface(Box rect):IControl(rect) {}
  ~Surface() override { [scene release]; [frame release]; [capture release]; }
  Map scene=nil,frame=nil;
  std::deque<Action> actions;
  int paints=0;
  Str capture=nil;
  void receive(Map data, bool document) {
    Map &slot=document?scene:frame;
    if(document && ![scene[@"view"] isEqual:data[@"view"]]) {
      [frame release]; frame=nil;
    }
    if(document && ![scene[@"view"] isEqual:data[@"view"]]) actions.clear();
    [data retain]; [slot release]; slot=data;

    SetDirty(false);
  }
  void Draw(IGraphics& g) override {
    @autoreleasepool {
      if(!scene || !frame) { g.FillRect(bg,mRECT); return; }
      if(capture) g.StartLayer(this,mRECT);
      g.FillRect(bg,mRECT);
      if([scene[@"view"] isEqual:@"song"]) arrangement(g);
      else if([scene[@"view"] isEqual:@"bar"]) transport(g);
      else score(g);
      if(capture) {
        auto layer=g.EndLayer();
        RawBitmapData pixels;
        g.GetLayerBitmapData(layer,pixels);
        int w=layer->GetAPIBitmap()->GetWidth(),h=layer->GetAPIBitmap()->GetHeight();
        auto data=pixels.Get();
        NSBitmapImageRep *rep=[[NSBitmapImageRep alloc] initWithBitmapDataPlanes:&data pixelsWide:w pixelsHigh:h bitsPerSample:8 samplesPerPixel:4 hasAlpha:YES isPlanar:NO colorSpaceName:NSDeviceRGBColorSpace bytesPerRow:4*w bitsPerPixel:32];
        [[rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}] writeToFile:capture atomically:YES];
        [rep release]; [capture release]; capture=nil;
        g.DrawLayer(layer);
      }
      ++paints;
    }
  }
  void transport(IGraphics& g) {
    g.FillRect(rgb(0xf3f6f5),mRECT);
    if(frame[@"pulse"]){
      float travel=n(frame[@"pulse"]);
      for(int k=0;k<4;k++){
        float l=mRECT.R*k*.25f;
        g.FillRect(k<=int(travel*4)?rgb(0x098577):rgb(0xc7dbd7),{l,mRECT.B-3,l+mRECT.R*.25f-2,mRECT.B});
      }
    }
    int i=0;
    for(Str title in @[@"Play",@"Pause",@"Stop",@"All Sound Off"]) {
      Box b=button(i);
      bool active=i==0 && [frame[@"running"] boolValue];
      g.FillRoundRect(active?rgb(0x13695d):i==3?rgb(0xf7e5e3):rgb(0xe0e8e7),b,6);
      auto ink=active?white:i==3?rgb(0x9a333a):rgb(0x203936);
      float x=b.L+15,y=b.MH();
      if(i==0) g.FillTriangle(ink,x-3,y-5,x+5,y,x-3,y+5);
      if(i==1) for(int dx:{-4,1}) g.FillRect(ink,{x+dx,y-5,x+dx+3,y+5});
      if(i==2) g.FillRect(ink,{x-4,y-4,x+4,y+4});
      if(i<3) b.L+=15;
      text(g,b,title,13,ink);
      ++i;
    }
    text(g,{385,0,mRECT.R-10,mRECT.B},frame[@"label"],13,rgb(0x1d3838),true,true);
  }
  Box button(int i) const {
    float x=i==3?260:10+80*i;
    return {x,4,x+(i==3?110:75),mRECT.B-4};
  }
  void score(IGraphics& g) {
    const bool map=[scene[@"view"] isEqual:@"flows"];
    float w=n(frame[@"w"]),h=n(frame[@"h"]),ox=n(frame[@"x"]),oy=n(frame[@"y"]);
    if(w<=0 || h<=0) return;
    auto cell=[&](float col,float row){
      float x=ox+w*col,y=oy+h*row;
      return Box(x,y,x+w,y+h);
    };
    int cols=[scene[@"cols"] intValue],rows=[scene[@"rows"] intValue];
    float right=ox+w*cols,bottom=oy+h*rows;
    g.FillRect(map?rgb(0x1c2426):rgb(0x1a2022),{ox,oy,right,bottom});
    float dx=w*ceilf((map?25:7)/w),dy=h*ceilf((map?18:7)/h);
    for(float x=ox+std::max(0.f,floorf(-ox/dx))*dx;x<=std::min(mRECT.R,right)+.1f;x+=dx) {
      g.DrawLine(rgb(0x30393b),x,oy,x,bottom);
    }
    for(float y=oy+std::max(0.f,floorf(-oy/dy))*dy;y<=std::min(mRECT.B,bottom)+.1f;y+=dy) {
      g.DrawLine(rgb(0x30393b),ox,y,right,y);
    }
    for(Map tile in scene[@"tiles"]) {
      int k=[tile[@"idx"] intValue];
      Box b=cell(k%cols,k/cols);
      if(!b.Intersects(mRECT)) continue;
      bool flow=[tile[@"kind"] isEqual:@"flow"];
      if(map && !flow) {
        if(std::min(w,h)>8) g.FillCircle(rgb(0x718683),b.MW(),b.MH(),2);
        continue;
      }
      bool note=[tile[@"hue"] length]>0;
      Color hue=hex(tile[@"hue"]), ink=note?tint(hue,white,.74):flow?rgb(0xa2f0da):white;
      Color paper=note?tint(rgb(0x22272a),hue,.32):flow?rgb(0x25433e):rgb(0x293134);
      if(std::min(w,h)<6) {
        g.FillRect(note?hue:flow?lime:grey,{b.L,b.T,b.L+std::max(w,2.f),b.T+std::max(h,2.f)});
        continue;
      }
      b=b.GetPadded(-.6);
      g.FillRoundRect(paper,b,w>=64&&h>=60?5:1);
      if(note) g.FillRect(hue,{b.L+1,b.B-3,b.R-1,b.B-1});
      bool wide=w>=65 && h>=34;
      bool tall=wide && h>=74;
      if(tall && !map) text(g,{b.R-57,b.T+3,b.R-3,b.T+18},[NSString stringWithFormat:@"%d · %d",k%cols,k/cols],10,grey,true);
      bool details=wide && [tile[@"detail"] length] && !map;
      float cy=b.MH()-(details?7:0);
      Str label=(wide&&!map)?tile[@"caption"]:tile[@"mark"];
      text(g,{b.L+2,cy-std::min(12.f,h*.44f),b.R-2,cy+std::min(12.f,h*.44f)},label,
           wide?std::min(tall?21.f:16.f,w*.21f):std::min(12.f,h*.54f),ink,!wide);
      if(details) text(g,{b.L+3,cy+8,b.R-3,std::min(b.B-2,cy+23)},tile[@"detail"],11,tint(grey,white,.52),true);
      int hits=std::min(int(w/4),[tile[@"hits"] intValue]);
      if(hits>1 && h>=26) for(int j=0;j<hits;++j) {
        float x=b.L+3+j*(b.W()-6)/hits;
        g.FillRect(ink,{x,b.T+2,x+(b.W()-6)/hits*.65f,b.T+4});
      }
      if(w>32 && [tile[@"slide"] boolValue]) g.DrawLine(white,b.R-11,b.B-6,b.R-3,b.B-12,nullptr,1.5);
    }
    for(List clock in scene[@"clocks"]){
      Box zone=cell(n(clock[0]),n(clock[1])).Union(cell(n(clock[0])+n(clock[2])-1,n(clock[1])+n(clock[3])-1));
      Color ice=rgb(0x72e3dd);
      g.DrawRect(ice,zone.GetPadded(-1),nullptr,1.5f);
      if(zone.W()>60&&h>60){
        float length=std::min(zone.W()-6,[(NSString*)clock[4] length]*6.8f+12);
        Box badge(zone.L+3,zone.T+4,zone.L+3+length,zone.T+20);
        g.FillRoundRect(rgb(0x103e40),badge,3);
        text(g,badge,clock[4],10,ice,true);
      }
    }
    // The trace is sampled from score time, so pause and seek need no animation clock.
    for(List mark in frame[@"trace"]){
      Box b=cell(n(mark[0]),n(mark[1]));
      if(b.R<0||b.B<0||b.L>mRECT.R||b.T>mRECT.B)continue;
      float life=n(mark[3]),d=std::min(w,h);
      Color c=hex(mark[2]);
      g.FillRect(Color(int(48*life*life),c.R,c.G,c.B),b.GetPadded(-std::min(1.f,d*.1f)));
      if(d>12){
        float x=b.MW(),y=b.B-std::min(10.f,h*.22f);
        g.FillCircle(Color(int(155*life),c.R,c.G,c.B),x,y,1+life*2);
        g.DrawLine(Color(int(115*life),c.R,c.G,c.B),x,y,x-n(mark[4])*w*.42f,y-n(mark[5])*h*.36f,nullptr,1.6f);
      }
    }
    List selection=frame[@"selection"];
    if(selection.count==4) {
      Box box=cell(n(selection[0]),n(selection[1])).Union(cell(n(selection[2]),n(selection[3])));
      g.FillRect(Color(22,220,246,155),box);
      g.DrawRect(lime,box.GetPadded(-1),nullptr,2);
    }
    for(List route in frame[@"routes"]) {
      Color c=hex(route[0]);
      List points=route[1],caller=route[3],entry=route[4];
      Box first=cell(n(caller[0]),n(caller[1])),target=cell(n(entry[0]),n(entry[1]));
      float phase=n(route[5]);
      float offset=std::max(0.f,h*.5f-std::min(10.f,h*.24f));
      bool preview=map&&phase<0;
      float lateral=0;
      if(preview){
        // Separate opposing tracks. Keep the same part hue on every path.
        float side=([route[2] isEqual:@"←"]||[route[2] isEqual:@"↑"])?-1.f:1.f;
        offset=side*std::min(8.f,h*.19f);
        lateral=side*std::min(8.f,w*.19f);
        if(side<0)c=tint(c,white,.43f);
      }
      float tx=target.MW()+lateral,ty=target.MH()+offset;
      float sx=first.MW(),sy=preview?first.B-6:first.MH()+offset;
      // The launch connector runs between label baselines, not through text.
      float rail=first.T<target.T?first.B: first.T;
      float trunk=first.L<target.L?target.L:target.R;
      if(first.L==target.L) trunk=target.L;
      if(first.T!=target.T || first.L!=target.L) {
        Color wire=tint(bg,c,preview?.36f:.85f);
        float thickness=preview?1.f:2.f;
        g.DrawLine(wire,sx,sy,sx,rail,nullptr,thickness);
        g.DrawLine(wire,sx,rail,trunk,rail,nullptr,thickness);
        g.DrawLine(wire,trunk,rail,trunk,ty,nullptr,thickness);
        g.DrawLine(wire,trunk,ty,tx,ty,nullptr,thickness);
        g.FillCircle(c,sx,sy,3);
      }
      Box prev;
      bool hasPrev=false;
      int segment=0;
      for(List pair in points) {
        Box b=cell(n(pair[0]),n(pair[1]));
        b.L+=lateral;b.R+=lateral;
        float x=b.MW(),y=b.MH()+offset;
        if(map && phase>=0) g.FillRect(tint(bg,c,.32),b.GetPadded(-1));
        if(hasPrev && fabsf(x-prev.MW())<=w+0.1f && fabsf(y-prev.MH()-offset)<=h+0.1f) {
          float px=prev.MW(),py=prev.MH()+offset;
          float age=segment<[(List)route[7] count]?std::max(0.f,phase-n(route[7][segment])):0;
          Color trace=tint(c,bg,std::min(.68f,age*.85f));
          g.DrawLine(trace,px,py,x,y,nullptr,map?3.f:2.f);
          if(map&&std::max(fabsf(x-px),fabsf(y-py))>23){
            float angle=atan2f(y-py,x-px),u=cosf(angle),v=sinf(angle);
            float mx=(px+x)*.5f,my=(py+y)*.5f;
            g.FillTriangle(trace,mx+4*u,my+4*v,mx-3*u+4*v,my-3*v-4*u,mx-3*u-4*v,my-3*v+4*u);
          }
        }
        prev=b; hasPrev=true;++segment;
      }
      if(!hasPrev) continue;
      float rad=std::max(2.f,std::min(6.f,std::min(w,h)*.15f));
      g.FillTriangle(lime,tx-rad,ty,tx,ty-rad,tx+rad,ty);
      g.FillTriangle(lime,tx-rad,ty,tx,ty+rad,tx+rad,ty);
      if(preview){
        g.FillCircle(bg,prev.MW(),prev.MH()+offset,rad+1);
        g.FillCircle(c,prev.MW(),prev.MH()+offset,rad*.7f);
      }else g.DrawRect(c,prev.GetPadded(-1.5),nullptr,2);
      if(map&&phase<0&&w>32&&h>24){
        g.FillRect(tint(bg,c,.55f),{first.L+3,first.B-7,first.R-3,first.B-4});
        for(NSNumber *knot in route[7]){
          float tick=first.L+3+(w-6)*n(knot);
          g.DrawLine(white,tick,first.B-10,tick,first.B-3,nullptr,1.5);
        }
      }
      if(phase>=0) {
        g.FillRect(c,{first.L,first.B-3,first.L+w*phase,first.B-1});
        if(w>38 && h>16) for(NSNumber *knot in route[7]) {
          float x=first.L+w*n(knot);
          g.DrawLine(white,x,first.B-6,x,first.B-1);
        }
        if(map){
          float endX=prev.MW(),endY=prev.MH()+offset;
          float halo=rad+2.f;
          g.FillCircle(Color(58,c.R,c.G,c.B),endX,endY,halo*1.7f);
          g.FillCircle(c,endX,endY,halo);
          g.FillCircle(white,endX,endY,halo*.45f);
        }
        g.FillRect(c,{prev.L,prev.B-4,prev.L+w*phase,prev.B-1});
        if(map && w>45 && h>26) text(g,prev.GetPadded(-4),route[6],14,white,true);
      }
      if(!preview && w>=25 && h>=18) {
        float x=prev.R-std::min(12.f,w*.25f),y=prev.MH()+offset;
        float r=std::min(8.f,h*.22f);
        g.FillCircle(c,x,y,r);
        text(g,{x-r,y-r,x+r,y+r},route[2],r*1.8f,white,true);
      }
    }
    for(List part in frame[@"heads"]) {
      Box b=cell(n(part[0]),n(part[1]));
      Color c=hex(part[2]);
      if(part.count>6&&[frame[@"motion"] boolValue]&&w>14&&h>14){
        float progress=n(part[4]),vx=n(part[5]),vy=n(part[6]);
        float u=progress*progress*(3-2*progress);
        float x=b.MW()+vx*(u-.5f)*(w-12),y=b.MH()+vy*(u-.5f)*(h-12);
        if(vx)y=b.B-std::min(10.f,h*.24f);
        else x=b.R-std::min(10.f,w*.24f);
        Color light=tint(c,white,.35f+.4f*(1-u));
        for(int j=3;j>0;--j){
          g.DrawRect(Color(35*j,c.R,c.G,c.B),b.GetPadded(-j),nullptr,2);
          g.FillCircle(Color(19*j,c.R,c.G,c.B),x,y,j*std::min(5.f,std::min(w,h)*.15f));
        }
        g.FillCircle(light,x,y,3.6f);g.FillCircle(white,x,y,1.6f);
        if(w>=58&&h>=32)for(int k=1;k<4;++k){
          float tx=b.L+2+(w-4)*k*.25f;
          g.DrawLine(k<=progress*4?white:grey,tx,b.B-8,tx,b.B-5);
        }
      }
      if(part.count>4&&w>=10&&h>=10){
        float progress=n(part[4]);
        float pulse=(1.f-progress)*(1.f-progress);
        g.FillRect(Color(int(52*pulse),c.R,c.G,c.B),b.GetPadded(-1));
        g.DrawRect(tint(c,white,.5f*pulse),b.GetPadded(-1.5f),nullptr,1.5f);
        if(w>22&&h>18)g.FillRect(white,{b.L+2,b.B-5,b.L+2+(w-4)*progress,b.B-3});
      }
      if(h>30 && w>38) g.DrawLine(c,b.L+2,b.T+2,b.L+2,b.B-2,nullptr,2);
      Box badge(b.L+1,b.T+1,b.L+std::min(33.f,std::max(7.f,w-2)),b.T+std::min(17.f,std::max(10.f,h*.34f)));
      g.FillRoundRect(c,badge,3);
      if(w>=15 && h>=10) text(g,badge,part[3],std::min(11.f,badge.H()+1),white,true);
    }
    if(map){
      // Paint rulers last so scrolling routes cannot obscure coordinates.
      g.FillRect(rgb(0x20292c),{0,0,mRECT.R,22});
      g.FillRect(rgb(0x20292c),{0,0,34,mRECT.B});
      g.DrawLine(rgb(0x405054),34,22,mRECT.R,22);
      g.DrawLine(rgb(0x405054),34,22,34,mRECT.B);
      int sx=std::max(1,int(ceilf(34/w))),sy=std::max(1,int(ceilf(18/h)));
      for(int i=std::max(0,int((34-ox)/w)/sx*sx);i<cols;i+=sx){
        float x=ox+(i+.5f)*w;
        if(x>mRECT.R)break;
        if(x<34)continue;
        bool hot=selection.count==4&&i==[selection[2] intValue];
        text(g,{std::max(34.f,x-17),1,x+17,21},@(i).stringValue,11,hot?lime:grey,true);
      }
      for(int i=std::max(0,int((22-oy)/h)/sy*sy);i<rows;i+=sy){
        float y=oy+(i+.5f)*h;
        if(y>mRECT.B)break;
        if(y<22)continue;
        bool hot=selection.count==4&&i==[selection[3] intValue];
        text(g,{0,std::max(22.f,y-9),33,y+9},@(i).stringValue,11,hot?lime:grey,true);
      }
    }
  }
  void arrangement(IGraphics& g) {
    List lanes=scene[@"lanes"],sections=scene[@"sections"];
    float left=n(frame[@"left"]),scale=n(frame[@"scale"]),x0=left-n(frame[@"px"]),y0=58-n(frame[@"py"]);
    int choice=[frame[@"choice"] intValue],pid=[frame[@"part"] intValue];
    if(!sections.count) {
      text(g,mRECT,@"Choose Add Section… to start arranging this grid.",15,grey);return;
    }
    int i=0;
    for(List s in sections) {
      float x=x0+n(s[0])*scale,r=x0+n(s[1])*scale;
      bool selected=choice==i++;
      bool playing=[frame[@"running"] boolValue]&&n(frame[@"beat"])>=n(s[0])&&n(frame[@"beat"])<n(s[1]);
      if(r<left || x>=mRECT.R) continue;
      int j=0;
      for(List item in s[4]) {
        List lane=lanes[j];float y=y0+30*j++;
        if(y+30<58 || y>=mRECT.B) continue;
        Box b(x+1,y+2,r-1,y+28);
        if(b.W()<1) continue;
        Color hue=hex(lane[2]);bool on=[item[0] boolValue];
        bool focus=selected&&pid==[lane[0] intValue];
        Color paper=on?tint(bg,hue,.49):rgb(0x222a2c);
        if(selected||pid==[lane[0] intValue])paper=tint(paper,lime,focus?.16f:.055f);
        g.FillRoundRect(paper,b,3);
        if(playing&&on){
          float strength=n(frame[@"levels"][[lane[0] stringValue]]);
          g.FillRoundRect(Color(int(84*strength),hue.R,hue.G,hue.B),b,3);
        }
        if(on) g.FillRect(hue,{b.L,b.T,b.L+std::min(b.W(),3.f),b.B});
        if(focus) g.DrawRoundRect(lime,b,3,nullptr,2);
        if([item[1] boolValue]) g.FillTriangle(rgb(0xffce65),r-9,y+2,r-1,y+2,r-1,y+10);
        text(g,{x+6,y+3,r-4,y+27},item[2],12,on?white:grey,true,true);
      }
      g.FillRect(selected?rgb(0x394b3d):rgb(0x262e30),{x,0,r-1,58});
      text(g,{x+5,2,r-2,24},(r-x>=62?[@"BAR " stringByAppendingString:s[3]]:s[3]),11,selected?lime:grey,true,true);
      text(g,{x+5,23,r-2,52},s[2],13,white,false,true);
      if(selected) g.FillRect(lime,{x,55,r,58});
      if(playing)g.FillRect(rgb(0xff8879),{x,0,x0+scale*n(frame[@"beat"]),3});
    }
    float play=x0+scale*n(frame[@"beat"]);
    if(play>=left) g.DrawLine(rgb(0xff8879),play,0,play,mRECT.B,nullptr,2);
    g.FillRect(rgb(0x202729),{0,0,left,mRECT.B});
    i=0;
    for(List lane in lanes) {
      float y=y0+30*i++;
      if(y+30<58 || y>mRECT.B) continue;
      if([lane[0] intValue]==pid) g.FillRect(rgb(0x34413c),{0,y,left,y+30});
      Box b(8,y+6,43,y+24);
      g.FillRoundRect(hex(lane[2]),b,4);
      text(g,b,lane[1],11,white,true);
      float strength=n(frame[@"levels"][[lane[0] stringValue]]);
      if(strength>0)g.FillRect(hex(lane[2]),{8,y+26,8+35*strength,y+28});
      text(g,{50,y,left-4,y+30},lane[3],13,white,false,true);
    }
    g.FillRect(rgb(0x202729),{0,0,left,58});
    text(g,{10,0,left,58},@"PLAYHEAD / PART",11,grey,true,true);
  }
  void OnMouseDown(float x,float y,const IMouseMod& m) override {
    if([scene[@"view"] isEqual:@"bar"]) {
      for(int i=0;i<4;++i) if(button(i).Contains(x,y)) actions.push_back({5,0,0,i});
    } else if(!m.R) actions.push_back({1,x,y,m.S});
  }
  void OnMouseDblClick(float x,float y,const IMouseMod& m) override {
    if([scene[@"view"] isEqual:@"song"]) actions.push_back({2,x,y,0});
    else OnMouseDown(x,y,m);
  }
  void OnMouseDrag(float x,float y,float dx,float dy,const IMouseMod& m) override {
    if(m.R || m.A) actions.push_back({3,-dx,-dy,0});
    else if([scene[@"view"] isEqual:@"grid"]) actions.push_back({1,x,y,1});
  }
  void OnMouseWheel(float x,float y,const IMouseMod& m,float d) override {
    NSEvent *event=NSApp.currentEvent;
    if(event.type==NSEventTypeScrollWheel && [scene[@"view"] isEqual:@"song"] && !m.C && !m.A) {
      float dx=event.scrollingDeltaX,dy=event.scrollingDeltaY;
      float pixels=event.hasPreciseScrollingDeltas?1.f:24.f;
      actions.push_back({3,-pixels*(dx+(m.S?dy:0)),m.S?0:-pixels*dy,0});
      return;
    }
    if(!d) return;
    if(m.C || m.A || [scene[@"view"] isEqual:@"grid"]) actions.push_back({4,x,y,d>0?1:-1});
    else actions.push_back({3,m.S?-24*d:0,m.S?0:-24*d,0});
  }
};
class Studio final : public IGEditorDelegate {
public:
  Studio(): IGEditorDelegate(0) { SetSizeConstraints(1,20000,1,20000); }
  void BeginInformHostOfParamChangeFromUI(int) override {}
  void EndInformHostOfParamChangeFromUI(int) override {}
  IGraphics* CreateGraphics() override { return new IGraphicsMac(*this,640,400,60,1); }
  Surface *surface=nullptr;
  NSView *view=nil;
  id gesture=nil;
  void LayoutUI(IGraphics* g) override {
    if(!surface) {
      g->LoadFont("ui","Helvetica Neue",ETextStyle::Normal);
      g->LoadFont("code","Menlo",ETextStyle::Normal);
      surface=new Surface(g->GetBounds());
      g->AttachControl(surface);
    }
  }
};
}
@interface StudioPinch : NSObject {
@public Surface *surface;
}
- (void)change:(NSMagnificationGestureRecognizer*)recognizer;
@end
@implementation StudioPinch
- (void)change:(NSMagnificationGestureRecognizer*)recognizer {
  NSPoint point=[recognizer locationInView:recognizer.view];
  if(!recognizer.view.isFlipped) point.y=recognizer.view.bounds.size.height-point.y;
  int change=std::clamp(int(recognizer.magnification*10000),-5000,5000);
  if(abs(change)>1) {
    surface->actions.push_back({4,float(point.x),float(point.y),change});
    recognizer.magnification=0;
  }
}
@end
extern "C" {
void* studio_open(NSView *parent) {
  auto *s=new Studio;
  s->view=(NSView*)s->OpenWindow(parent);
  [s->view setHidden:YES];
  StudioPinch *pinch=[[StudioPinch alloc] init];
  pinch->surface=s->surface;
  s->gesture=pinch;
  auto recog=[[NSMagnificationGestureRecognizer alloc] initWithTarget:pinch action:@selector(change:)];
  [s->view addGestureRecognizer:recog];
  [recog release];
  return s;
}
void studio_place(Studio *s,int x,int y,int w,int h) {
  if(w<2||h<2) { [s->view setHidden:YES]; return; }
  auto *g=s->GetUI();
  if(![s->view.superview isFlipped]) y=s->view.superview.bounds.size.height-y-h;
  if(g->Width()!=w || g->Height()!=h) {
    g->Resize(w,h,1);
    s->surface->SetTargetAndDrawRECTs(g->GetBounds());
  }
  [s->view setFrame:NSMakeRect(x,y,w,h)];
  [s->view setHidden:NO];
  g->SetAllControlsDirty();
}
void studio_send(Studio *s,const char *json,int document) {
  @autoreleasepool {
    auto data=[NSData dataWithBytesNoCopy:(void*)json length:strlen(json) freeWhenDone:NO];
    Map m=[NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
    if(m) s->surface->receive(m,document);
  }
}
int studio_next(Studio *s,Action *a) {
  auto &q=s->surface->actions;
  if(q.empty()) return 0;
  *a=q.front(); q.pop_front(); return 1;
}
int studio_paints(Studio *s) { return s->surface->paints; }
void studio_close(Studio *s) { s->CloseWindow(); [s->gesture release]; delete s; }
}

// Test via the normal Cocoa hit-test and event path. Never post system events.
extern "C" int studio_test_click(Studio *s,float x,float y) {
  NSView *v=s->view;
  NSWindow *w=v.window;
  NSPoint pos=[v convertPoint:NSMakePoint(x,v.isFlipped?y:v.bounds.size.height-y) toView:nil];
  NSView *root=w.contentView;
  if([root hitTest:[root.superview convertPoint:pos fromView:nil]]!=v) return 0;
  for(auto type:{NSEventTypeLeftMouseDown,NSEventTypeLeftMouseUp}) {
    NSEvent *e=[NSEvent mouseEventWithType:type location:pos modifierFlags:0 timestamp:NSProcessInfo.processInfo.systemUptime windowNumber:w.windowNumber context:nil eventNumber:1 clickCount:1 pressure:1];
    [w sendEvent:e];
  }
  return 1;
}
extern "C" void studio_preview(Studio *s,const char *file) {
  [s->surface->capture release];
  s->surface->capture=[[NSString alloc] initWithUTF8String:file];
  s->surface->SetDirty(false);
}
