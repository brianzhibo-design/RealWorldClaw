// Run the same renderer and scanout transform used in the MCU. Output RGB24 to stdout.
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "orbit.h"
_Alignas(4) static uint8_t field[ORBIT_BYTES],rgb[SIDE*SIDE*3];
static uint16_t scan[SIDE*SIDE];
static void get(int o) {
    for(int y=0;y<240;y+=8)orbit_scan(scan+y*SIDE,y,8,o);
}
static uint16_t value(int i){
    uint16_t v=scan[i];return (uint16_t)(v<<8|v>>8);
}
static void check(void){
    static const int corner[]={24*240+24,24*240+215,215*240+24,215*240+215};
    uint64_t seen[8]={0};
    orbit_frame(field,0,0,0,0,1);
    for(int i=0;i<8;i++){
        get(i);
        for(int j=0;j<4;j++)seen[i]=(seen[i]<<16)|value(corner[j]);
        for(int j=0;j<i;j++)assert(seen[i]!=seen[j]);
    }
    assert(seen[0]==UINT64_C(0xf80007e0001fffff));
    assert(seen[4]==UINT64_C(0x07e0f800ffff001f));
    for(int k=0;k<7;k++)for(int j=0;j<30;j++){
        orbit_frame(field,UINT32_MAX-j*9191,k,4*j,j&1,0);get(j&7);
        int count=0;
        for(int i=0;i<SIDE*SIDE;i++)count+=value(i)!=0;
        assert(count>9000 && count<34000);
        for(int i=0;i<4;i++)assert(value(corner[i])==0);
    }
    fprintf(stderr,"OK: 8 transforms, 210 state frames, dark corners, pixel count, RGB565 byte order\n");
}
int main(void){
    check();
    orbit_reset();
    for(int f=0;f<320;f++){
        int state=f<80?0:f<110?1:f<140?2:f<170?3:f<200?4:f<230?5:f<270?6:0;
        orbit_frame(field,100*f,state,state==1?(f*23)%100:0,true,false);get(0);
        for(int i=0;i<SIDE*SIDE;i++){
            unsigned u=value(i);
            rgb[i*3]=(u>>11)*255/31;rgb[i*3+1]=((u>>5)&63)*255/63;rgb[i*3+2]=(u&31)*255/31;
        }
        assert(fwrite(rgb,1,sizeof rgb,stdout)==sizeof rgb);
    }
    return 0;
}
