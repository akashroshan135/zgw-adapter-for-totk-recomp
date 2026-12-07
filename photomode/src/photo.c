// Photo Mode integration. Input is expressed as remapped game actions.
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
#include <stdlib.h>
#include "cfg.h"
#include "host.h"
#include "input.h"
#include "input_map.h"
#include "platform/platform.h"
#include "photo.h"
#include "audio.h"
#include "ui/menu.h"
static int shot, hud = 1, filter, hide_game_hud=1;
static uint64_t shot_ready;
static int gameplay_allowed,inventory_hint, entry_phase;
static uint64_t entry_until, release_until;
static int ignore_jump_until_release;
void photo_set_context(int gameplay,int inventory) { __atomic_store_n(&gameplay_allowed,gameplay,__ATOMIC_RELEASE);__atomic_store_n(&inventory_hint,inventory,__ATOMIC_RELEASE); }
int photo_gameplay_allowed(void) { return __atomic_load_n(&gameplay_allowed,__ATOMIC_ACQUIRE); }
int photo_inventory_hint(void) { return __atomic_load_n(&inventory_hint,__ATOMIC_ACQUIRE); }
int photo_all_hud_hidden(void) { return photo_active() && !__atomic_load_n(&hud,__ATOMIC_RELAXED); }
static void initialize_lens(void);
static void off(void) { for(int i=0;i<2 && freecam_state()!=FREECAM_OFF;i++)freecam_cycle(); }
void photo_keyboard_toggle(void) {
 if(photo_active())off();
 else if(photo_gameplay_allowed() && freecam_available()){initialize_lens();freecam_cycle();}
}
int photo_hide_game_hud(void) { return photo_active() && (photo_all_hud_hidden() || __atomic_load_n(&hide_game_hud,__ATOMIC_RELAXED) || __atomic_load_n(&shot,__ATOMIC_ACQUIRE)); }
static float roll,fov=51.2f;
static unsigned fov_bits=0x424ccccd;
float photo_fov_degrees(void){unsigned bits=__atomic_load_n(&fov_bits,__ATOMIC_ACQUIRE);float value;memcpy(&value,&bits,4);return value;}
static void publish_fov(void){unsigned bits;memcpy(&bits,&fov,4);__atomic_store_n(&fov_bits,bits,__ATOMIC_RELEASE);}
static void initialize_lens(void){const char *v=cfg_get("TOTK_FOV");int pct=v?atoi(v):100;pct=pct<70?70:pct>140?140:pct;fov=51.2f*pct/100.f;publish_fov();}

static uint64_t previous, last_ns;
static int chord_latched, was_active, previous_mode;
static char original_fov[40], original_sat[40], original_contrast[40], original_preset[40];
static PlatMutex status_lock=PLAT_MUTEX_INIT;
int photo_active(void) { return freecam_state() != FREECAM_OFF; }
int photo_take_shot(void) { if(plat_now_ns()<__atomic_load_n(&shot_ready,__ATOMIC_ACQUIRE))return 0; return __atomic_exchange_n(&shot,0,__ATOMIC_ACQ_REL); }
void photo_status(float *r,float *f,int *v,int *h) {
 plat_mutex_lock(&status_lock); *r=roll; *f=fov; *v=filter; *h=hud; plat_mutex_unlock(&status_lock);
}
static void remember(char *dst,const char *key,const char *fallback) {
 const char *s=cfg_get(key); snprintf(dst,40,"%s",s && *s?s:fallback);
}
void photo_label(int action,char *out,int n) {
 uint8_t ids[8];
 if(input_kbm_last()) {
  int count=input_map_keys_of(&input_map,action,ids,8);
  if(count>0) {snprintf(out,n,"%s",input_key_name(ids[0]));return;}
 }
 int layout=input_pad_layout(); if(layout<0)layout=PAD_LAYOUT_XBOX;
 int count=input_map_pads_of(&input_map,action,layout,ids,8);
 static const char *physical[]={"none","A","B","X","Y","L3","R3","LB","RB","Menu","View","Left","Up","Right","Down","LT","RT"};
 if(count>0 && ids[0]<=PAD_ZR) {
  const char *name=physical[ids[0]];
  if(layout==PAD_LAYOUT_NINTENDO && ids[0]>=PAD_SOUTH && ids[0]<=PAD_NORTH) {
   static const char *nin[]={"B","A","Y","X"};name=nin[ids[0]-PAD_SOUTH];
  }
  snprintf(out,n,"%s",name);
 } else snprintf(out,n,"%s",input_action_name(action));
}
unsigned photo_icon_code(int action) {
 if(input_kbm_last())return 0;
 uint8_t ids[8];int layout=input_pad_layout();if(layout<0)layout=PAD_LAYOUT_XBOX;
 int n=input_map_pads_of(&input_map,action,layout,ids,8);if(n<1)return 0;
 static const unsigned codes[]={0,0xe040,0xe041,0xe042,0xe043,0xe056,0xe057,0xe044,0xe045,0xe04b,0xe04c,0xe062,0xe060,0xe063,0xe061,0xe046,0xe047};
 return ids[0]<sizeof codes/sizeof *codes?codes[ids[0]]:0;
}
void photo_controls(uint64_t *buttons) {
 uint64_t b=*buttons, pressed=b & ~previous;
 if(menu_is_open()) { previous=b; last_ns=plat_now_ns(); return; }
 plat_mutex_lock(&status_lock);
 uint64_t now=plat_now_ns(); double dt=last_ns ? (now-last_ns)/1e9:0; last_ns=now; if(dt>.1)dt=.1;
 // Activation consumes release on the native Map slot, first cancelling the wheel while L is held.
 // This gives the game a cancel press before L is released; it cannot select the highlighted ability.
 int active_before=photo_active();
 if(active_before && !photo_gameplay_allowed()) {off();release_until=now+200000000ull;active_before=0;}
 if(!active_before && !entry_phase && !chord_latched && photo_gameplay_allowed() && photo_wheel_selected() &&
    (previous & (1ull<<B_L)) && !(b & (1ull<<B_L)) && freecam_available()) {
  entry_phase=1;entry_until=now+80000000ull;chord_latched=1;ignore_jump_until_release=0;
 }
 if(entry_phase) {
  *buttons=entry_phase==1?((1ull<<B_L)|(1ull<<B_B)):(1ull<<B_B);
  if(now>=entry_until) {
   if(entry_phase==1) {entry_phase=2;entry_until=now+80000000ull;}
   else { entry_phase=0;initialize_lens();freecam_cycle();*buttons=0; }
  }
  previous=b;plat_mutex_unlock(&status_lock);return;
 }
 if(ignore_jump_until_release && !(b & (1ull<<B_X)))ignore_jump_until_release=0;
 if(active_before) {
  if(pressed & (1ull<<B_B)) {off();release_until=now+200000000ull;}
  else if(!ignore_jump_until_release && (pressed & (1ull<<B_X))) {
   if(freecam_state()==FREECAM_MOVE)freecam_cycle();
   else photo_camera_free();
  }
 }
 if(chord_latched) {
  *buttons &= ~((1ull<<B_L)|(1ull<<B_X));
  if(!(b & ((1ull<<B_L)|(1ull<<B_X))))chord_latched=0;
 }
 if(now<release_until)*buttons=0;
 int active=photo_active();
 if(active && !was_active) {
  photo_audio_event(PHOTO_SOUND_OPEN);
  remember(original_fov,"TOTK_FOV","100"); remember(original_sat,"TOTK_COLOR_SATURATION","100");
  remember(original_contrast,"TOTK_COLOR_CONTRAST","100"); remember(original_preset,"TOTK_COLOR_PRESET","custom");
  int pct=atoi(original_fov);pct=pct<70?70:pct>140?140:pct;fov=51.2f*pct/100.f;publish_fov(); filter=0;roll=0;__atomic_store_n(&hud,1,__ATOMIC_RELAXED);
 }
 if(active) {
  if(was_active && previous_mode!=freecam_state())photo_audio_event(PHOTO_SOUND_SWITCH);
  photo_audio_tilt(chord_latched?0:((int)(b>>B_R&1)-(int)(b>>B_L&1)));
  if(!chord_latched)roll += (float)(((int)(b>>B_R&1)-(int)(b>>B_L&1))*dt*0.7);
  roll=remainderf(roll,6.2831853f); photo_roll_set(roll);
  int zoom_direction=(int)(b>>B_RIGHT&1)-(int)(b>>B_LEFT&1);
  if(zoom_direction) {
   double lens=tan(fov*3.141592653589793/360.0);
   double elapsed=dt;
   if(pressed & ((1ull<<B_LEFT)|(1ull<<B_RIGHT)))elapsed+=.08;
   lens*=exp(zoom_direction*elapsed*2.2);
   fov=(float)(atan(lens)*360.0/3.141592653589793);
   fov=fmaxf(.05f,fminf(179.95f,fov));publish_fov();
   photo_audio_event(PHOTO_SOUND_ADJUST);
  }
  if(pressed & (1ull<<B_UP))freecam_speed_click(1);
  if(pressed & (1ull<<B_DOWN))freecam_speed_click(0);
  if(pressed & (1ull<<B_Y)) {
   photo_audio_event(PHOTO_SOUND_ADJUST);filter=(filter+1)%3;
   cfg_set("TOTK_COLOR_PRESET",filter?"custom":original_preset);
   cfg_set("TOTK_COLOR_SATURATION",filter==1?"0":filter==2?"70":original_sat);
   cfg_set("TOTK_COLOR_CONTRAST",filter==2?"125":original_contrast);
  }
  if(pressed & (1ull<<B_PLUS))photo_open_gallery();
  if(pressed & (1ull<<B_MINUS))__atomic_store_n(&hud,!__atomic_load_n(&hud,__ATOMIC_RELAXED),__ATOMIC_RELAXED);
  if(pressed & (1ull<<B_STICK_R))__atomic_store_n(&hide_game_hud,!__atomic_load_n(&hide_game_hud,__ATOMIC_RELAXED),__ATOMIC_RELAXED);
  if(pressed & (1ull<<B_A)) {
   __atomic_store_n(&shot_ready,now+200000000ull,__ATOMIC_RELEASE);
   __atomic_store_n(&shot,1,__ATOMIC_RELEASE);
  }
 }
 if(!active && was_active) {
  photo_audio_event(PHOTO_SOUND_CLOSE);photo_audio_motion(0);photo_audio_tilt(0);
  cfg_set("TOTK_COLOR_PRESET",original_preset);
  cfg_set("TOTK_FOV",original_fov); cfg_set("TOTK_COLOR_SATURATION",original_sat);
  cfg_set("TOTK_COLOR_CONTRAST",original_contrast);photo_roll_set(0);
 }
 if(active && freecam_state()==FREECAM_LOCK) {
  uint64_t controls=(1ull<<B_L)|(1ull<<B_R)|(1ull<<B_LEFT)|(1ull<<B_RIGHT)|(1ull<<B_UP)|(1ull<<B_DOWN)|(1ull<<B_Y)|(1ull<<B_MINUS)|(1ull<<B_A)|(1ull<<B_STICK_R)|(1ull<<B_PLUS);
  *buttons &= ~controls;
 }
 previous=b;was_active=active;previous_mode=freecam_state(); plat_mutex_unlock(&status_lock);
}
