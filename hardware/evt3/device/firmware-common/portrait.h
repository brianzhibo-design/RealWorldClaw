#pragma once
// Glass Studio v1. Only pixels and beat timings reach flash. No executable assets.
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
enum { ART_PIXELS=18*18, ART_FIRST=17, ART_SIZE=ART_FIRST+ART_PIXELS*3, ART_CHUNK=48 };
typedef struct { uint8_t bytes[ART_SIZE]; } portrait_t;
static inline unsigned beat(const portrait_t *p,unsigned i){
    return p->bytes[5+2*i]+256u*p->bytes[6+2*i];
}
static inline bool valid_art(const portrait_t *p){
    unsigned n=p->bytes[4];
    if(memcmp(p->bytes,"GSA1",4)||n<1||n>6||beat(p,0))return false;
    for(unsigned i=1;i<6;i++){
        unsigned t=beat(p,i),gap=t-beat(p,i-1);
        if(i<n?(t>4400||gap<80||gap>900):t!=0)return false;
    }
    for(unsigned i=ART_FIRST;i<ART_SIZE;i++)if(p->bytes[i]>9)return false;
    return true;
}
static inline uint32_t art_crc(const portrait_t *p){
    uint32_t v=~0u;
    for(int i=0;i<ART_SIZE;i++){
        v^=p->bytes[i];
        for(int j=0;j<8;j++)v=(v>>1)^((v&1)?0xedb88320u:0);
    }
    return ~v;
}
static inline bool unhex(const char *s,int n,uint32_t *v){
    *v=0;
    for(int i=0;i<n;i++){
        char c=s[i];
        unsigned d=(c>='0'&&c<='9')?c-'0':(c>='a'&&c<='f')?c-'a'+10:16;
        if(d>15)return false;
        *v=(*v<<4)|d;
    }
    return true;
}
typedef struct { portrait_t image; uint32_t crc; unsigned used; bool receiving; } upload_t;
// Called from the single console worker only. The caller supplies a persistent write + readback.
typedef bool (*art_store)(const portrait_t *);
static inline bool art_receive(upload_t *u,const char *s,art_store store){
    if(!strncmp(s,"begin ",6)){
        u->used=0;
        u->receiving=strlen(s)==14&&unhex(s+6,8,&u->crc);
        return u->receiving;
    }
    if(!u->receiving)return false;
    if(!strcmp(s,"save")){
        u->receiving=false;
        return u->used==ART_SIZE&&valid_art(&u->image)&&art_crc(&u->image)==u->crc&&store(&u->image);
    }
    size_t len=strlen(s);
    uint32_t off;
    if(len<11||len>9+2*ART_CHUNK||strncmp(s,"put ",4)||s[8]!=' '||!(len&1)||
       !unhex(s+4,4,&off)||off!=u->used||off+(len-9)/2>ART_SIZE)return false;
    for(size_t i=9;i<len;i+=2){
        uint32_t v;
        if(!unhex(s+i,2,&v))return false;
        u->image.bytes[off++]=(uint8_t)v;
    }
    u->used=off;
    return true;
}
