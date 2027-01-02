// Host test for the actual upload parser, NVS integration (mock backend), and display paths.
#include "viewport.h"
#include "knock.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int portMUX_TYPE;
typedef int nvs_handle_t;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(x) ((void)(x))
#define portEXIT_CRITICAL(x) ((void)(x))
#define NVS_READWRITE 1
#define NVS_READONLY 0
#define ESP_OK 0
static char response[256];
static unsigned char disk[1100];
static size_t stored;
static bool fail;
static void emit(const char *s){snprintf(response,sizeof(response),"%s",s);}
static int nvs_open(const char *ns,int mode,int *handle){
    (void)mode;assert(!strcmp(ns,"studio"));*handle=1;return 0;
}
static int nvs_get_blob(int h,const char *key,void *buf,size_t *n){
    assert(h==1&&!strcmp(key,"skin"));
    if(!stored||*n<stored)return -1;
    memcpy(buf,disk,stored);*n=stored;return 0;
}
static int nvs_set_blob(int h,const char *key,const void *buf,size_t n){
    assert(h==1&&!strcmp(key,"skin")&&n<=sizeof(disk));
    if(fail)return -1;
    memcpy(disk,buf,n);stored=n;return 0;
}
static int nvs_commit(int h){return h!=1;}
static void nvs_close(int h){assert(h==1);}
#include "../../device/firmware-common/art_console.h"

_Alignas(4) static uint8_t canvas[ORBIT_BYTES];
static void command(const char *s,bool success){
    assert(art_command(s));
    assert(strstr(response,success?"\"art\":true":"\"art\":false"));
}
static void feed(const portrait_t *p,unsigned crc,bool expected){
    char line[128];
    snprintf(line,sizeof(line),"art begin %08x",crc);
    command(line,true);
    for(int i=0;i<ART_SIZE;i+=48){
        int n=snprintf(line,sizeof(line),"art put %04x ",i);
        for(int j=0;j<48&&i+j<ART_SIZE;j++)n+=snprintf(line+n,sizeof(line)-n,"%02x",p->bytes[i+j]);
        assert(n<128);command(line,true);
    }
    command("art save",expected);
}
static void raster(bool movie){
    uint16_t line[240];
    static uint8_t rgb[SIDE*SIDE*3];
    int order[]={0,1,2,3,4,5,6};
    for(int i=0;i<7;i++)for(int j=0;j<24;j++){
        unsigned ms=(i*24+j)*65;
        studio_draw(canvas,ms,order[i],54,true,false);
        if(movie){orbit_rgb(rgb);assert(fwrite(rgb,1,sizeof(rgb),stdout)==sizeof(rgb));}
        for(int kind=0;kind<2;kind++){
            viewport_t v=viewport(kind,j%8,false,(j%4)*45000u,j%2?4:-4,j%3?4:-4,j%2);
            int lit=0;
            for(int y=0;y<v.panel_px;y++){
                sample_row(line,y,&v,false);
                for(int x=0;x<v.panel_px;x++)lit+=line[x]!=0;
            }
            assert(lit>10);
        }
    }
}
int main(int argc,char **argv){
    start_art(true);
    if(argc>1&&!strcmp(argv[1],"--wire")){
        char s[128];while(fgets(s,sizeof(s),stdin)){
            s[strcspn(s,"\r\n")]=0;
            if(!strcmp(s,"status"))puts("{\"board\":\"nova\",\"fw\":\"1.2-evt3-studio\"}");
            else if(art_command(s))puts(response);
            else puts("{}");
            fflush(stdout);
        }return 0;
    }
    assert(valid_art(&cursor_art)&&art_crc(&cursor_art)==0x809ef077);
    if(argc>1&&!strcmp(argv[1],"--movie")){raster(true);return 0;}
    assert(art_mode==CURSOR);
    assert(!art_command("usb on"));
    command("art save",false); command("art begin 1234567g",false);
    command("art begin ffffffff",true);
    command("art put 0001 00",false);command("art put 0000 ff",true);
    command("art put 0000 01",false);command("art save",false);
    portrait_t test=cursor_art;
    test.bytes[ART_FIRST]=7;
    feed(&test,art_crc(&test),true);
    start_art(true);assert(art_mode==CUSTOM&&!memcmp(&installed,&test,sizeof(test)));
    feed(&cursor_art,0x909ef077,false);
    fail=true;feed(&cursor_art,art_crc(&cursor_art),false);fail=false;
    test.bytes[ART_FIRST]=10;feed(&test,art_crc(&test),false);
    test=cursor_art;test.bytes[7]=30;feed(&test,art_crc(&test),false);
    command("art begin 12345678",true);command("art cancel",true);command("art save",false);
    start_art(true);assert(art_mode==CUSTOM&&installed.bytes[ART_FIRST]==7);
    raster(false);
    command("art luma",true);start_art(true);assert(art_mode==LUMA);
    command("art reset",true);start_art(true);assert(art_mode==CURSOR);
    start_art(false);command("art luma",false);assert(art_mode==CURSOR);
    knock_t k={0};int32_t quiet[]={0,0,1000},tap[]={0,0,1520};
    for(int t=0;t<=900;t+=15)assert(!knock_update(&k,quiet,t));
    assert(knock_update(&k,tap,915));assert(!knock_update(&k,quiet,930));
    assert(!knock_update(&k,tap,1800));
    puts("PASS C parser, NVS double, cold restore, interruption, corrupt data, seven states x24 x2 panels, knock samples");
}
