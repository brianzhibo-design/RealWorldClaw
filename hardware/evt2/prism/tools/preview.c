#include <stdio.h>
#include <stdlib.h>
#include <assert.h>
#include "viewport.h"
_Alignas(4) static uint8_t surface[ORBIT_BYTES],rgb[128*128*3];
static uint16_t row[242];
static int checked;
static void check(int lcd,int test,int view,int step,int state){
    unsigned ms=45000u*step;
    viewport_t v=viewport(lcd,view,test,ms,step%2?-4:4,step>1?-4:4,step&1);
    orbit_frame(surface,ms,state,0,true,test);
    unsigned nonzero=0;
    int m=(v.panel_px-v.active_px)/2;
    for(int y=0;y<v.panel_px;y++){
        row[0]=row[v.panel_px+1]=0xda7a;
        sample_row(row+1,y,&v,test);
        assert(row[0]==0xda7a&&row[v.panel_px+1]==0xda7a);
        for(int x=0;x<v.panel_px;x++){
            if(x<m+v.x||x>=m+v.x+v.active_px||y<m+v.y||y>=m+v.y+v.active_px)
                assert(row[x+1]==0);
            nonzero+=!!row[x+1];
        }
        if(test&&y==m+v.y)assert(row[1+m+v.x]==0xffff&&row[m+v.x+v.active_px]==0xffff);
    }
    assert(nonzero>200&&nonzero<(unsigned)(v.active_px*v.active_px));checked++;
}
int main(void){
    for(int lcd=0;lcd<2;lcd++)
        for(int view=0;view<8;view++)
            for(int step=0;step<4;step++)
                for(int state=0;state<8;state++)check(lcd,state==7,view,step,state%7);
    fprintf(stderr,"OK: %d simulated frames, 2 panel formats, 8 transforms, margins, color swap, offsets, 4 drift phases, 7 faces and test pattern\n",checked);
    orbit_reset();
    for(int f=0;f<320;f++){
        int state=f<80?0:f<110?1:f<140?2:f<170?3:f<200?4:f<230?5:f<270?6:0;
        orbit_frame(surface,f*100,state,0,true,false);
        viewport_t v=viewport(false,0,false,f*100,0,0,false);
        for(int y=0;y<128;y++){
            sample_row(row,y,&v,false);
            for(int x=0;x<128;x++){
                unsigned c=__builtin_bswap16(row[x]);int i=(128*y+x)*3;
                rgb[i]=(c>>11)*255/31;rgb[i+1]=((c>>5)&63)*255/63;rgb[i+2]=(c&31)*255/31;
            }
        }
        assert(fwrite(rgb,1,sizeof rgb,stdout)==sizeof rgb);
    }
}
