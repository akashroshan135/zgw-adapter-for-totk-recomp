// Small polyphonic UI mixer. All clips are decoded locally from the player's game.
#include <windows.h>
#include <SDL3/SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <math.h>
#include "cfg.h"
#include "host.h"
#include "audio.h"
static INIT_ONCE once=INIT_ONCE_STATIC_INIT;
static SRWLOCK mutex=SRWLOCK_INIT;
static SDL_AudioStream *stream;
static struct {float *pcm;size_t frames;} clips[PHOTO_SOUND_COUNT];
static struct {int clip;size_t frame;float gain;int active;} voices[12];
static ULONGLONG last_motion,last_tilt,last_adjust;
static int was_moving,tilt_direction;
static float master=1;
static unsigned mixed_blocks;
static uint16_t le16(const unsigned char *p){return (uint16_t)(p[0]|p[1]<<8);}
static uint32_t le32(const unsigned char *p){return (uint32_t)p[0]|(uint32_t)p[1]<<8|(uint32_t)p[2]<<16|(uint32_t)p[3]<<24;}
static int load_clip(int id,const char *name){
 char path[MAX_PATH],exe[MAX_PATH];GetModuleFileNameA(NULL,exe,MAX_PATH);char *p=strrchr(exe,92);if(p)*p=0;
 snprintf(path,sizeof path,"%s/PhotoMode-Assets/%s.wav",exe,name);
 FILE *f=fopen(path,"rb");if(!f)return 0;fseek(f,0,SEEK_END);long size=ftell(f);rewind(f);
 if(size<44 || size>16000000){fclose(f);return 0;}
 unsigned char *b=malloc((size_t)size);if(!b){fclose(f);return 0;}
 if(fread(b,1,(size_t)size,f)!=(size_t)size){fclose(f);free(b);return 0;}fclose(f);
 int channels=0,format=0,bits=0,rate=0;unsigned char *pcm=NULL;size_t bytes=0;
 if(memcmp(b,"RIFF",4)||memcmp(b+8,"WAVE",4)){free(b);return 0;}
 for(size_t off=12;off+8<=(size_t)size;){
  uint32_t n=le32(b+off+4);if(n>(size_t)size-off-8)break;
  if(!memcmp(b+off,"fmt ",4)&&n>=16){format=le16(b+off+8);channels=le16(b+off+10);rate=(int)le32(b+off+12);bits=le16(b+off+22);}
  if(!memcmp(b+off,"data",4)){pcm=b+off+8;bytes=n;}
  off+=8+(size_t)n+(n&1);
 }
 if(format!=1 || (channels!=1&&channels!=2)||rate!=48000||bits!=16||!pcm||!bytes){free(b);return 0;}
 size_t frames=bytes/(2*channels);float *out=malloc(frames*2*sizeof(float));if(!out){free(b);return 0;}
 for(size_t i=0;i<frames;i++)for(int ch=0;ch<2;ch++)out[i*2+ch]=(int16_t)le16(pcm+2*(i*channels+(channels==1?0:ch)))/32768.f;
 clips[id].pcm=out;clips[id].frames=frames;free(b);return 1;
}
static void SDLCALL feed(void *ud,SDL_AudioStream *s,int additional,int total){
 (void)ud;(void)total;float out[2048];
 while(additional>0){
  int bytes=additional>(int)sizeof out?(int)sizeof out:additional;bytes-=bytes%8;if(!bytes)break;
  size_t frames=(size_t)bytes/8;memset(out,0,(size_t)bytes);
  AcquireSRWLockExclusive(&mutex);
  for(int v=0;v<12;v++)if(voices[v].active){
   int id=voices[v].clip;
   for(size_t i=0;i<frames;i++){
    size_t at=voices[v].frame;if(at>=clips[id].frames){voices[v].active=0;break;}
    float gain=voices[v].gain*master;
    // A short ramp prevents edge clicks when small UI samples overlap.
    if(at<96)gain*=at/96.f;
    if(clips[id].frames-at<96)gain*=(clips[id].frames-at)/96.f;
    out[2*i]+=clips[id].pcm[2*at]*gain;out[2*i+1]+=clips[id].pcm[2*at+1]*gain;voices[v].frame++;
   }
  }
  mixed_blocks++;ReleaseSRWLockExclusive(&mutex);
  for(size_t i=0;i<frames*2;i++)out[i]=fmaxf(-1.f,fminf(1.f,out[i]));
  SDL_PutAudioStreamData(s,out,bytes);additional-=bytes;
 }
}
static BOOL CALLBACK initialize(PINIT_ONCE init,PVOID param,PVOID *ctx){
 (void)init;(void)param;(void)ctx;
 const char *audio=cfg_get("TOTK_AUDIO");if(audio && !strcmp(audio,"none"))return TRUE;
 if(!SDL_InitSubSystem(SDL_INIT_AUDIO)){rt_log("Photo Mode audio: init failed: %s",SDL_GetError());return TRUE;}
 const char *names[]={"open","close","move","tilt","adjust","switch","shutter"};int count=0;
 for(int i=0;i<PHOTO_SOUND_COUNT;i++)count+=load_clip(i,names[i]);
 SDL_AudioSpec spec={SDL_AUDIO_F32,2,48000};stream=SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK,&spec,feed,NULL);
 if(stream)SDL_ResumeAudioStreamDevice(stream);
 rt_log("Photo Mode audio: %d/%d original clips loaded, mixer %s",count,PHOTO_SOUND_COUNT,stream?"ready":SDL_GetError());return TRUE;
}
void photo_audio_event(int event){
 if(event<0||event>=PHOTO_SOUND_COUNT)return;InitOnceExecuteOnce(&once,initialize,NULL,NULL);if(!stream||!clips[event].pcm)return;
 const char *v=cfg_get("TOTK_VOLUME"),*s=cfg_get("TOTK_VOLUME_SFX");
 float volume=(v?strtof(v,NULL):100)/100.f*(s?strtof(s,NULL):100)/100.f;
 float levels[]={.65f,.5f,.12f,.18f,.3f,.35f,.9f};
 AcquireSRWLockExclusive(&mutex);master=fmaxf(0,fminf(1,volume));
 ULONGLONG now=GetTickCount64();
 if(event==PHOTO_SOUND_ADJUST && now-last_adjust<90){ReleaseSRWLockExclusive(&mutex);return;}
 if(event==PHOTO_SOUND_ADJUST)last_adjust=now;
 int slot=-1;for(int i=0;i<12;i++)if(!voices[i].active){slot=i;break;}
 if(slot<0)slot=0;
 voices[slot].clip=event;voices[slot].frame=0;voices[slot].gain=levels[event];voices[slot].active=1;
 ReleaseSRWLockExclusive(&mutex);
}
void photo_audio_motion(int moving){
 ULONGLONG now=GetTickCount64();int play=0;
 AcquireSRWLockExclusive(&mutex);if(moving&&(!was_moving||now-last_motion>=450)){last_motion=now;play=1;}was_moving=moving;ReleaseSRWLockExclusive(&mutex);
 if(play)photo_audio_event(PHOTO_SOUND_MOVE);
}
void photo_audio_tilt(int dir){
 ULONGLONG now=GetTickCount64();int play=0;
 AcquireSRWLockExclusive(&mutex);if(dir&&(dir!=tilt_direction||now-last_tilt>=600)){last_tilt=now;play=1;}tilt_direction=dir;ReleaseSRWLockExclusive(&mutex);
 if(play)photo_audio_event(PHOTO_SOUND_TILT);
}
void photo_audio_shutdown(void){
 if(stream){SDL_DestroyAudioStream(stream);stream=NULL;}
 for(int i=0;i<PHOTO_SOUND_COUNT;i++){free(clips[i].pcm);clips[i].pcm=NULL;}
 rt_log("Photo Mode audio: %u mixed blocks",mixed_blocks);
}

int photo_audio_ready(void){int n=0;for(int i=0;i<PHOTO_SOUND_COUNT;i++)n+=clips[i].pcm!=NULL;return stream && n==PHOTO_SOUND_COUNT;}
unsigned photo_audio_blocks(void){AcquireSRWLockShared(&mutex);unsigned n=mixed_blocks;ReleaseSRWLockShared(&mutex);return n;}
