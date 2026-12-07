#pragma once
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
void photo_controls(uint64_t *buttons);
void photo_roll_set(float value);
int photo_active(void);
void photo_status(float *roll, float *fov, int *filter, int *hud);
int photo_take_shot(void);
int photo_hide_game_hud(void);
void photo_set_context(int gameplay,int inventory);
int photo_gameplay_allowed(void);
int photo_inventory_hint(void);
int photo_all_hud_hidden(void);
void photo_keyboard_toggle(void);
void photo_open_gallery(void);
void photo_camera_free(void);
void photo_wheel_scan(uint64_t screen);
int photo_wheel_get(float *x,float *y,int *selected);
int photo_wheel_selected(void);
void photo_label(int action, char *out, int n);
unsigned photo_icon_code(int action);
float photo_fov_degrees(void);
#ifdef __cplusplus
}
#endif
