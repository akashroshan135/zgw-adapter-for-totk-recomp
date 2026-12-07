// Reuse the native wheel's Map slot, Pa_Circle_07. Native focus chooses the slot;
// no physical stick angles or controller button positions are assumed.
#include <stdint.h>
#include <string.h>
#include "host.h"
#include "input.h"
#include "platform/platform.h"
#include "photo.h"
static PlatMutex lock=PLAT_MUTEX_INIT;
static int opened,selected;
static float icon_x,icon_y;
static uint64_t text_pane,hidden_icon;static unsigned char text_flag,icon_flag;
static int ok(uint64_t p,uint64_t n){return p>=0x10000 && p<(1ull<<47) && mem_guest_readable(p,n);}
static uint64_t ptr(uint64_t p){uint64_t v;memcpy(&v,(void *)(uintptr_t)p,8);return v;}
static int named(uint64_t p,const char *name){char b[25];if(!ok(p,0xc8))return 0;memcpy(b,(void *)(uintptr_t)(p+0xb0),24);b[24]=0;return !strcmp(b,name);}
static uint64_t find(uint64_t p,const char *name,int depth){
 if(!ok(p,0xc8))return 0;if(named(p,name))return p;if(depth>=16)return 0;
 uint64_t head=p+0x20,link=ptr(head);
 for(int i=0;i<128 && link!=head;i++){
  if(!ok(link,16))break;uint64_t child=link-8;
  if(!ok(child,0xc8)||ptr(child+0x18)!=p)break;
  uint64_t hit=find(child,name,depth+1);if(hit)return hit;link=ptr(link);
 }
 return 0;
}
static int shown(uint64_t pane) {
 if(!ok(pane,0xc8) || !(*(unsigned char *)(uintptr_t)(pane+0x58)&1) || !*(unsigned char *)(uintptr_t)(pane+0x59))return 0;
 for(int i=0;i<32;i++) {
  pane=ptr(pane+0x18);if(!pane)return 1;if(!ok(pane,0xc8))return 0;
  unsigned char flag=*(unsigned char *)(uintptr_t)(pane+0x58);
  if(!(flag&1) || ((flag&2) && !*(unsigned char *)(uintptr_t)(pane+0x59)))return 0;
 }
 return 0;
}
static void restore(void) {
 if(hidden_icon && named(hidden_icon,"P_App_00")) {
  unsigned char *f=(unsigned char *)(uintptr_t)(hidden_icon+0x58);*f=(*f&~1u)|(icon_flag&1u);
 }
 if(text_pane && named(text_pane,"T_Text_00")) {
  unsigned char *f=(unsigned char *)(uintptr_t)(text_pane+0x58);*f=(*f&~1u)|(text_flag&1u);
 }
 hidden_icon=text_pane=0;
}
int photo_wheel_get(float *x,float *y,int *s){plat_mutex_lock(&lock);int open=opened;*x=icon_x;*y=icon_y;*s=selected;plat_mutex_unlock(&lock);return open;}
int photo_wheel_selected(void){plat_mutex_lock(&lock);int s=opened&&selected;plat_mutex_unlock(&lock);return s;}
void photo_wheel_scan(uint64_t screen){
 int active=0,sel=0;float x=0,y=0;
 if(screen && ok(screen,0x176)){
  uint64_t layout=ptr(screen+0x28),root=ok(layout,0x20)?ptr(layout+0x18):0;
  uint64_t pose_title=find(root,"T_ZGW_Title_00",0);
  uint64_t pose_guide=find(root,"N_ZGW_PoseGuide_00",0);
  int pose_mode=shown(pose_title) || (!pose_title && shown(pose_guide));
  if(pose_mode) {
   // ZGW owns native label visibility in pose mode. Do not resurrect the old Map label.
   text_pane=0;restore();plat_mutex_lock(&lock);opened=selected=0;plat_mutex_unlock(&lock);return;
  }
  uint64_t slot=find(root,"Pa_Circle_07",0),icon=slot?find(slot,"P_App_00",0):0;
  int usable=0;uint64_t node=menu_ui_button("PaShortCutMainItemBtn_00","Pa_Circle_07",&usable),focus=0;char name[64];
  menu_ui_focus(name,sizeof name,&focus);sel=node && focus==node;
  if(icon && ok(icon,0xc8)) {
   memcpy(&x,(void *)(uintptr_t)(icon+0x7c),4);memcpy(&y,(void *)(uintptr_t)(icon+0x8c),4);
   if(hidden_icon!=icon) {restore();hidden_icon=icon;icon_flag=*(unsigned char *)(uintptr_t)(icon+0x58);}
   *(unsigned char *)(uintptr_t)(icon+0x58)&=~1u;active=1;
   // Native focus can briefly be empty during wheel animations; a fully visible cursor is the fallback.
   uint64_t cursor=find(slot,"N_Cursor_00",0);
   if(!node && cursor && ok(cursor,0x60))sel=(*(unsigned char *)(uintptr_t)(cursor+0x58)&1) && *(unsigned char *)(uintptr_t)(cursor+0x59)>200;
  }
  uint64_t text=find(root,"T_Text_00",0);
  if(sel && text && ok(text,0x60)) {
   if(text_pane!=text){text_pane=text;text_flag=*(unsigned char *)(uintptr_t)(text+0x58);}
   *(unsigned char *)(uintptr_t)(text+0x58)&=~1u;
  } else if(text_pane && named(text_pane,"T_Text_00")) {
   unsigned char *f=(unsigned char *)(uintptr_t)(text_pane+0x58);*f=(*f&~1u)|(text_flag&1u);text_pane=0;
  }
  static int logged,last=-1;
  if(logged<8 && (last!=sel || !active)) {rt_log("Photo Mode wheel: slot %#llx icon %#llx node %#llx focus %#llx selected=%d xy=%.1f,%.1f",(unsigned long long)slot,(unsigned long long)icon,(unsigned long long)node,(unsigned long long)focus,sel,x,y);logged++;last=sel;}
 }
 if(!screen)restore();
 plat_mutex_lock(&lock);opened=active;selected=sel;icon_x=x;icon_y=y;plat_mutex_unlock(&lock);
}
