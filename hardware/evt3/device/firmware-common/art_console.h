#pragma once
#include "portrait.h"
#include "cursor.h"
#include "orbit.h"
// One console task writes, one renderer takes a snapshot. Never hold a spinlock over NVS.
static portMUX_TYPE art_mux=portMUX_INITIALIZER_UNLOCKED;
static enum art_mode { CURSOR, CUSTOM, LUMA } art_mode;
static portrait_t installed;
static upload_t upload;
static bool art_storage;
static uint32_t art_fingerprint;
static const char *const modes[]={"cursor","custom","luma"};
static void activate_art(enum art_mode mode,const portrait_t *p){
    art_fingerprint=mode==LUMA?0:art_crc(p);
    portENTER_CRITICAL(&art_mux);
    if(mode==CUSTOM)installed=*p;
    art_mode=mode;
    portEXIT_CRITICAL(&art_mux);
}
static bool read_art(nvs_handle_t h,portrait_t *p){
    size_t size=sizeof(*p);
    return nvs_get_blob(h,"skin",p,&size)==ESP_OK&&size==sizeof(*p)&&valid_art(p);
}
static void start_art(bool available){
    art_storage=available;
    activate_art(CURSOR,&cursor_art);
    nvs_handle_t h;
    if(available&&nvs_open("studio",NVS_READONLY,&h)==ESP_OK){
        portrait_t p;
        if(read_art(h,&p))activate_art(CUSTOM,&p);
        else {
            uint8_t option=0;
            size_t len=1;
            if(nvs_get_blob(h,"skin",&option,&len)==ESP_OK&&len==1&&option==LUMA)
                activate_art(LUMA,NULL);
        }
        nvs_close(h);
    }
}
static bool persist_art(const portrait_t *p,enum art_mode mode){
    nvs_handle_t h;
    if(!art_storage||nvs_open("studio",NVS_READWRITE,&h)!=ESP_OK)return false;
    uint8_t opt=mode;
    bool ok=nvs_set_blob(h,"skin",p?(const void*)p:&opt,p?sizeof(*p):1)==ESP_OK&&nvs_commit(h)==ESP_OK;
    if(ok&&p){
        portrait_t check;
        ok=read_art(h,&check)&&!memcmp(&check,p,sizeof(check));
    }else if(ok){
        size_t n=1;
        uint8_t check;
        ok=nvs_get_blob(h,"skin",&check,&n)==ESP_OK&&n==1&&check==opt;
    }
    nvs_close(h);
    if(ok)activate_art(mode,p?p:&cursor_art);
    return ok;
}
static bool save_custom(const portrait_t *p){return persist_art(p,CUSTOM);}
static bool art_command(const char *s){
    if(strncmp(s,"art ",4))return false;
    s+=4;
    bool ok;
    if(!strcmp(s,"info"))ok=true;
    else if(!strcmp(s,"reset")||!strcmp(s,"luma")){
        upload.receiving=false;
        ok=persist_art(NULL,!strcmp(s,"reset")?CURSOR:LUMA);
    }else if(!strcmp(s,"cancel")){
        upload.receiving=false;ok=true;
    }else ok=art_receive(&upload,s,save_custom);
    char out[132];
    snprintf(out,sizeof(out),"{\"art\":%s,\"used\":%u,\"mode\":\"%s\",\"crc\":\"%08lx\",\"storage\":%d}",
             ok?"true":"false",upload.receiving?upload.used:0,modes[art_mode],(unsigned long)art_fingerprint,art_storage);
    emit(out);
    return true;
}
static void studio_draw(uint8_t *surface,uint32_t t,int state,int level,bool connected,bool test){
    static portrait_t copy;
    portENTER_CRITICAL(&art_mux);
    enum art_mode mode=art_mode;
    if(mode==CUSTOM)copy=installed;
    portEXIT_CRITICAL(&art_mux);
    if(test||mode==LUMA)orbit_frame(surface,t,state,level,connected,test);
    else orbit_portrait(surface,t,state,level,connected,mode==CUSTOM?&copy:&cursor_art);
}
