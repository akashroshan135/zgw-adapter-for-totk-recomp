// Photo Mode: original layout inspired by TotK, using fonts extracted from the user's game.
#include "imgui.h"
#include "imgui_internal.h"
#include "photo.h"
#include "audio.h"
#include <stdio.h>
#include <string.h>
#include <windows.h>
#include <shellapi.h>
#include <mmsystem.h>
#include <math.h>
extern "C" {
#include "cfg.h"
#include "input.h"
#include "input_map.h"
#include "ui/menu.h"
int __real_menu_overlay_frame(uint64_t,const MenuTarget *,const char **);
void __real__ZN5ImGui6RenderEv(void);
bool __real__Z35ImGui_ImplVulkan_CreateFontsTexturev(void);
void __real_rt_write_png(const char *,const uint8_t *,uint32_t,uint32_t);
}
static bool photo_frame,clean_frame,hint_frame,wheel_frame;
static float wheel_x,wheel_y;static int wheel_selected;
static char shot_path[MAX_PATH];
static ImFont *game_font,*game_bold,*button_font;
static void game_path(char *dst,size_t n,const char *leaf) {
 char exe[MAX_PATH];GetModuleFileNameA(NULL,exe,MAX_PATH);char *slash=strrchr(exe,92);if(slash)*slash=0;
 snprintf(dst,n,"%s\\%s",exe,leaf);
}
extern "C" void photo_open_gallery(void) {
 char folder[MAX_PATH];game_path(folder,sizeof folder,"PhotoMode-Gallery");CreateDirectoryA(folder,NULL);
 ShellExecuteA(NULL,"open",folder,NULL,NULL,SW_SHOWNORMAL);
}
extern "C" bool __wrap__Z35ImGui_ImplVulkan_CreateFontsTexturev(void) {
 static bool loaded;
 if(!loaded) {
  loaded=true;char path[MAX_PATH];ImFontConfig config;config.OversampleH=3;config.OversampleV=2;
  game_path(path,sizeof path,"PhotoMode-Assets\\totk-ui.otf");
  if(GetFileAttributesA(path)!=INVALID_FILE_ATTRIBUTES)game_font=ImGui::GetIO().Fonts->AddFontFromFileTTF(path,48,&config,ImGui::GetIO().Fonts->GetGlyphRangesDefault());
  game_path(path,sizeof path,"PhotoMode-Assets\\totk-bold.otf");
  if(GetFileAttributesA(path)!=INVALID_FILE_ATTRIBUTES)game_bold=ImGui::GetIO().Fonts->AddFontFromFileTTF(path,48,&config,ImGui::GetIO().Fonts->GetGlyphRangesDefault());
  static const ImWchar button_ranges[]={0xe000,0xe0ff,0};
  game_path(path,sizeof path,"PhotoMode-Assets/controller-icons.otf");
  if(GetFileAttributesA(path)!=INVALID_FILE_ATTRIBUTES)button_font=ImGui::GetIO().Fonts->AddFontFromFileTTF(path,56,&config,button_ranges);
 }
 return __real__Z35ImGui_ImplVulkan_CreateFontsTexturev();
}
extern "C" void __wrap_rt_write_png(const char *path,const uint8_t *rgba,uint32_t w,uint32_t h) {
 __real_rt_write_png(path,rgba,w,h);
 if(!strstr(path,"PhotoMode-Gallery"))return;
 FILE *f=fopen(path,"rb");unsigned char sig[8]={0};if(!f)return;size_t got=fread(sig,1,8,f);fclose(f);
 static const unsigned char png[8]={137,80,78,71,13,10,26,10};
 if(got==8 && !memcmp(sig,png,8)) {
  photo_audio_event(PHOTO_SOUND_SHUTTER);
 }
}
extern "C" int photo_overlay_wanted(void) {
 float x,y;int selected;return photo_active() || photo_wheel_get(&x,&y,&selected);
}
static void label(int action,char *dst) {photo_label(action,dst,32);}
extern "C" int __wrap_menu_overlay_frame(uint64_t frame,const MenuTarget *t,const char **shot) {
 bool active=photo_active()!=0;hint_frame=false;
 wheel_frame=photo_wheel_get(&wheel_x,&wheel_y,&wheel_selected)!=0;
 photo_frame=active&&!menu_is_open();clean_frame=photo_frame&&photo_take_shot();
 int result=__real_menu_overlay_frame(frame,t,shot);
 if(clean_frame) {
  char folder[MAX_PATH];game_path(folder,sizeof folder,"PhotoMode-Gallery");CreateDirectoryA(folder,NULL);
  SYSTEMTIME st;GetLocalTime(&st);
  snprintf(shot_path,sizeof shot_path,"%s\\Photo-%04d%02d%02d-%02d%02d%02d-%03d.png",folder,st.wYear,st.wMonth,st.wDay,st.wHour,st.wMinute,st.wSecond,st.wMilliseconds);
  *shot=shot_path;
 }
 return result;
}
static void camera_icon(ImDrawList *d,float x,float y,float s,ImU32 color) {
 d->AddRect(ImVec2(x,y+4*s),ImVec2(x+26*s,y+22*s),color,3*s,0,1.5f*s);
 d->AddCircle(ImVec2(x+13*s,y+13*s),6*s,color,20,1.5f*s);
 d->AddRect(ImVec2(x+6*s,y),ImVec2(x+17*s,y+4*s),color,1*s,0,1.5f*s);
}
extern "C" void __wrap__ZN5ImGui6RenderEv(void) {
 if(photo_frame || wheel_frame || hint_frame) {
  const char *names[]={"##perf","##perft","##perfw","##perfp"};
  for(const char *name:names){ImGuiWindow *w=ImGui::FindWindowByName(name);if(w)w->Hidden=true;}
 }
 ImGuiIO &io=ImGui::GetIO();float k=io.DisplaySize.y/1080.f;if(k<.65f)k=.65f;
 ImDrawList *d=ImGui::GetForegroundDrawList();ImFont *body=game_bold?game_bold:(game_font?game_font:ImGui::GetFont());ImFont *bold=body;
 ImU32 white=IM_COL32(244,241,225,255),muted=IM_COL32(202,201,184,255),gold=IM_COL32(216,211,178,255);
 auto text=[&](float x,float y,const char *s,float size=21.f,ImU32 color=0, bool title=false) {
  d->AddText(title?bold:body,size*k,ImVec2(x,y),color?color:white,s);
 };
 auto glyph=[&](float x,float y,unsigned cp,float size=28.f) -> float {
  if(!button_font||!cp)return 0;
  char b[4]={(char)(0xe0|(cp>>12)),(char)(0x80|((cp>>6)&63)),(char)(0x80|(cp&63)),0};
  float width=button_font->CalcTextSizeA(size*k,10000,0,b).x;
  d->AddText(button_font,size*k,ImVec2(x,y-4*k),white,b);return width+9*k;
 };
 auto button=[&](float x,float y,int action,float size=28.f) -> float {
  unsigned cp=photo_icon_code(action);if(cp&&button_font)return glyph(x,y,cp,size);
  char key[32];label(action,key);float width=body->CalcTextSizeA(17*k,10000,0,key).x+14*k;
  d->AddRect(ImVec2(x,y-2*k),ImVec2(x+width,y+24*k),white,3*k,0,1.3f*k);
  text(x+7*k,y+1*k,key,17);return width+9*k;
 };
 auto prompt=[&](float &x,float y,int action,const char *caption,float size=21.f) {
  x+=button(x,y,action);text(x,y,caption,size);x+=body->CalcTextSizeA(size*k,10000,0,caption).x+30*k;
 };
 if(wheel_frame && !photo_frame) {
  float cx=io.DisplaySize.x*(.5f+wheel_x/1920.f),cy=io.DisplaySize.y*(.5f-wheel_y/1080.f);
  // Original filled camera silhouette with a transparent lens cutout, matching the game's simple camera mark.
  float hw=34*k,hh=22*k,radius=14*k;
  for(int i=0;i<64;i++) {
   float a0=(float)i*6.2831853f/64,a1=(float)(i+1)*6.2831853f/64;
   float x0=cosf(a0),y0=sinf(a0),x1=cosf(a1),y1=sinf(a1);
   float t0=ImMin(hw/(fabsf(x0)+.00001f),hh/(fabsf(y0)+.00001f));
   float t1=ImMin(hw/(fabsf(x1)+.00001f),hh/(fabsf(y1)+.00001f));
   d->AddQuadFilled(ImVec2(cx+x0*radius,cy+y0*radius),ImVec2(cx+x0*t0,cy+y0*t0),ImVec2(cx+x1*t1,cy+y1*t1),ImVec2(cx+x1*radius,cy+y1*radius),white);
  }
  d->AddQuadFilled(ImVec2(cx-18*k,cy-22*k),ImVec2(cx-12*k,cy-32*k),ImVec2(cx+12*k,cy-32*k),ImVec2(cx+18*k,cy-22*k),white);
  d->AddRectFilled(ImVec2(cx-29*k,cy-29*k),ImVec2(cx-19*k,cy-25*k),white);
  if(wheel_selected) {
   const char *title="Photo Mode";float size=32*k;
   float width=body->CalcTextSizeA(size,10000,0,title).x;
   d->AddText(body,size,ImVec2((io.DisplaySize.x-width)*.5f,io.DisplaySize.y*.68f),white,title);
  }
 }
 if(photo_frame&&!clean_frame&&!photo_all_hud_hidden()) {
  float roll,fov;int filter,hud;photo_status(&roll,&fov,&filter,&hud);
  d->AddRectFilled(ImVec2(0,0),ImVec2(io.DisplaySize.x,94*k),IM_COL32(12,18,15,165));
  camera_icon(d,48*k,31*k,1.4f*k,white);text(105*k,22*k,"Photo Mode",38,white,true);
  text(330*k,37*k,freecam_state()==FREECAM_MOVE?"Free Camera":"Fixed Camera",22,muted);
  float x=io.DisplaySize.x-380*k,y=175*k,w=327*k;
  d->AddRectFilled(ImVec2(x-22*k,y-20*k),ImVec2(x+w,y+300*k),IM_COL32(10,17,15,175));
  d->AddLine(ImVec2(x-4*k,y+39*k),ImVec2(x+w-18*k,y+39*k),gold,1*k);
  text(x,y,"Camera Settings",25,white,true);
  char line[200];snprintf(line,sizeof line,"Field of View           %.2f deg",fov);text(x,y+60*k,line);
  snprintf(line,sizeof line,"Roll                 %.1f",roll*57.29578f);text(x,y+101*k,line);
  const char *filters[]={"Original","Monochrome","Cinema"};snprintf(line,sizeof line,"Filter                  %s",filters[filter]);text(x,y+142*k,line);
  float xx=x;xx+=button(xx,y+194*k,B_LEFT,24);xx+=button(xx,y+194*k,B_RIGHT,24);text(xx,y+194*k,"FOV",18,muted);
  xx=x;xx+=button(xx,y+229*k,B_UP,24);xx+=button(xx,y+229*k,B_DOWN,24);text(xx,y+229*k,"Speed",18,muted);
  xx=x;xx+=button(xx,y+264*k,B_L,24);xx+=button(xx,y+264*k,B_R,24);text(xx,y+264*k,"Roll",18,muted);
  float bottom=io.DisplaySize.y-116*k;
  d->AddRectFilled(ImVec2(0,bottom-12*k),ImVec2(io.DisplaySize.x,io.DisplaySize.y),IM_COL32(10,16,14,190));
  float px=55*k;
  prompt(px,bottom+9*k,B_A,"Take Photo");prompt(px,bottom+9*k,B_X,"Switch Camera");prompt(px,bottom+9*k,B_Y,"Filter");prompt(px,bottom+9*k,B_B,"Exit");
  px=55*k;prompt(px,bottom+54*k,B_MINUS,"Hide All HUD",20);prompt(px,bottom+54*k,B_PLUS,"Open Photos Folder",20);
  px+=glyph(px,bottom+54*k,0xe05e);text(px,bottom+54*k,"Move",20);px+=90*k;
  px+=glyph(px,bottom+54*k,0xe05f);text(px,bottom+54*k,"Look",20);px+=90*k;
  px+=button(px,bottom+54*k,B_ZL);px+=button(px,bottom+54*k,B_ZR);text(px,bottom+54*k,"Up / Down",20);

 }
 __real__ZN5ImGui6RenderEv();
 if(clean_frame || (photo_frame&&photo_all_hud_hidden())) {
  ImDrawData *data=ImGui::GetDrawData();if(data){data->CmdListsCount=0;data->TotalIdxCount=0;data->TotalVtxCount=0;}
 }
}
