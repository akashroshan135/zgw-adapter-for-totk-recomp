#pragma once
#include <string.h>
enum { PHOTO_PLAYER=1, PHOTO_BLOCK=2, PHOTO_INVENTORY=4 };
// AppMap_00 alone is the gameplay minimap. Full map additionally opens AppMenuBG_00.
// EventFade_00 is an internal persistent screen and does not identify a cutscene.
static inline int photo_screen_flags(const char *name,int visible) {
 int flags=!strcmp(name,"PlayerStatus_00")?PHOTO_PLAYER:0;
 if(!visible)return flags;
 if(!strcmp(name,"Pouch_00") || !strcmp(name,"PauseMenuOverlay_00") || !strcmp(name,"ShortCut_00"))flags|=PHOTO_INVENTORY;
 if(!strncmp(name,"Pause",5)||!strncmp(name,"Title",5)||!strcmp(name,"AppMenuBG_00")||
    !strncmp(name,"EventMovie",10)||!strncmp(name,"Movie",5)||!strncmp(name,"MessageDialog",13)||
    !strncmp(name,"Shop",4)||!strncmp(name,"Loading",7)||!strcmp(name,"Pouch_00"))flags|=PHOTO_BLOCK;
 return flags;
}
