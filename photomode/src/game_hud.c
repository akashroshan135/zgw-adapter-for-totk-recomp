// Photo Mode HUD visibility, game 1.4.3 only.
// ScreenMgr/Layout offsets documented by valentderah/totk-pc-recomp runtime/menu_cursor.c
// and daniel-madrid-07/weeping-of-the-empire (MIT). See THIRD-PARTY-NOTICES.txt.
// Runs at the existing guest-thread UI poll; never on the renderer/input worker.
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include "platform/platform.h"
#include "host.h"
#include "layout.h"
#include "photo.h"
#include "input.h"
#include "context.h"
static uint64_t rd64(uint64_t at) { uint64_t v;memcpy(&v,(void *)(uintptr_t)at,8);return v; }
static int ok(uint64_t at,uint64_t size) {return at>=0x10000 && at<(1ull<<47) && mem_guest_readable(at,size);}
static int object(uint64_t at,uint64_t size) {
 if(!ok(at,size))return 0;uint64_t vt=rd64(at);
 return vt>=MOD_MAIN_BASE && vt<MOD_MAIN_BASE+0x3adf000;
}
static int hud_name(const char *n) {
 const char *names[]={"PlayerStatus_00","MiniMap_00","ActionGuide_00","CtrlGuide_00","LocationInfo_00","ChallengeLog_00","EnemyGauge_00","StaminaGauge_00","PlayerStatus3D_00","EnvironmentInfo_00","Location_00","EnemyInfo_00","BalloonMessage_00","PickUpWin_00","AppMap_00"};
 for(unsigned i=0;i<sizeof names/sizeof *names;i++)if(!strcmp(n,names[i]))return 1;
 return 0;
}
static int name_of(uint64_t lyt,char name[64]) {
 if(!ok(lyt,0x38))return 0;uint64_t n=rd64(lyt+0x30);
 if(!ok(n,64))return 0;memcpy(name,(void *)(uintptr_t)n,63);name[63]=0;return 1;
}
static void census(void) {
 int play=0,blocked=0,inventory=0;uint64_t wheel_screen=0;
 char observed[1800]={0};size_t used=0;
 uint64_t slot=MOD_MAIN_BASE+0x3acf960;
 if(!ok(slot,8)){photo_set_context(0,0);return;}
 uint64_t mgr=rd64(slot);if(!object(mgr,0x18)){photo_set_context(0,0);return;}
 int n;memcpy(&n,(void *)(uintptr_t)(mgr+8),4);uint64_t arr=rd64(mgr+0x10);
 if(n<1||n>1024||!ok(arr,(uint64_t)n*8)){photo_set_context(0,0);return;}
 for(int i=0;i<n;i++) {
  uint64_t scr=rd64(arr+8ull*i);if(!object(scr,0x176)||*(unsigned char *)(uintptr_t)(scr+0x16e)!=2)continue;
  char name[64];if(!name_of(rd64(scr+0x28),name))continue;
  
  
  uint64_t layout=rd64(scr+0x28);uint64_t root=ok(layout,0x20)?rd64(layout+0x18):0;
  int visible=ok(root,0x60) && (*(unsigned char *)(uintptr_t)(root+0x58)&1) && *(unsigned char *)(uintptr_t)(root+0x59);
  if(used<sizeof observed-90)used+=(size_t)snprintf(observed+used,sizeof observed-used," %s[%d]",name,visible);
  if(visible && !strcmp(name,"ShortCutMainItem_00"))wheel_screen=scr;
  int flags=photo_screen_flags(name,visible);
  play|=!!(flags&PHOTO_PLAYER);blocked|=!!(flags&PHOTO_BLOCK);inventory|=!!(flags&PHOTO_INVENTORY);
 }
 photo_wheel_scan(wheel_screen);
 int camera=input_camera_context();
 int live=camera==INPUT_CAM_FREE_ROAM || camera==INPUT_CAM_AIM || camera==INPUT_CAM_LOCK_ON || camera==INPUT_CAM_VEHICLE || camera==INPUT_CAM_MENU_WHEEL;
 static int logged,last_allowed=-1;static uint64_t next;
 uint64_t now=plat_now_ns();static uint64_t last_live;
 if(live||wheel_screen)last_live=now;
 int allowed=play && !blocked && (live || wheel_screen || (last_live && now-last_live<300000000ull));
 if(allowed!=last_allowed || (logged<20 && now>=next)) {
  rt_log("Photo Mode context: allowed=%d player=%d blocked=%d camera=%d screens:%s",allowed,play,blocked,camera,observed);
  last_allowed=allowed;logged++;next=now+2000000000ull;
 }
 photo_set_context(allowed,inventory && !photo_active());
}
static struct {uint64_t scr,lyt,root;unsigned char flag;} saved[64];
static unsigned count;
extern void __real_menu_cursor_poll(uint64_t *buttons);
void __wrap_menu_cursor_poll(uint64_t *buttons) {
 __real_menu_cursor_poll(buttons);
 static int attached;if(!attached){attached=1;rt_log("Photo Mode: UI context hook attached, game version %d",rt_game_version);}
 if(rt_game_version!=143)return;
 census();
 int hide=photo_hide_game_hud();
 if(!hide) {
  for(unsigned i=0;i<count;i++) {
   if(!object(saved[i].scr,0x176) || rd64(saved[i].scr+0x28)!=saved[i].lyt || !ok(saved[i].lyt,0x20) || rd64(saved[i].lyt+0x18)!=saved[i].root || !ok(saved[i].root,0x60))continue;
   char name[64];if(!name_of(saved[i].lyt,name)||!hud_name(name))continue;
   unsigned char *f=(unsigned char *)(uintptr_t)(saved[i].root+0x58);
   *f=(*f & ~1u)|(saved[i].flag & 1u);
  }
  count=0;return;
 }
 uint64_t slot=MOD_MAIN_BASE+0x3acf960;if(!ok(slot,8))return;
 uint64_t mgr=rd64(slot);if(!object(mgr,0x18))return;
 int n;memcpy(&n,(void *)(uintptr_t)(mgr+8),4);
 uint64_t arr=rd64(mgr+0x10);if(n<1||n>1024||!ok(arr,(uint64_t)n*8))return;
 for(int i=0;i<n;i++) {
  uint64_t scr=rd64(arr+8ull*i);if(!object(scr,0x176))continue;
  if(*(unsigned char *)(uintptr_t)(scr+0x16e)!=2)continue;
  uint64_t lyt=rd64(scr+0x28);char name[64];if(!name_of(lyt,name)||!hud_name(name))continue;
  uint64_t pane=rd64(lyt+0x18);if(!ok(pane,0x60))continue;
  unsigned j;for(j=0;j<count;j++)if(saved[j].scr==scr&&saved[j].lyt==lyt&&saved[j].root==pane)break;
  if(j==count) {
   if(count>=64)continue;
   saved[count].scr=scr;saved[count].lyt=lyt;saved[count].root=pane;
   saved[count].flag=*(unsigned char *)(uintptr_t)(pane+0x58);count++;
   rt_log("Photo Mode: HUD screen %s hidden",name);
  }
  *(unsigned char *)(uintptr_t)(pane+0x58)&=~1u;
 }
}
