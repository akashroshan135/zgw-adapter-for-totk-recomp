#pragma once
#ifdef __cplusplus
extern "C" {
#endif
enum { PHOTO_SOUND_OPEN,PHOTO_SOUND_CLOSE,PHOTO_SOUND_MOVE,PHOTO_SOUND_TILT,PHOTO_SOUND_ADJUST,PHOTO_SOUND_SWITCH,PHOTO_SOUND_SHUTTER,PHOTO_SOUND_COUNT };
void photo_audio_event(int event);
void photo_audio_motion(int moving);
void photo_audio_tilt(int direction);
void photo_audio_shutdown(void);
int photo_audio_ready(void);
unsigned photo_audio_blocks(void);
#ifdef __cplusplus
}
#endif
