#pragma once
#include "orbit.h"
#include <string.h>
typedef struct {
    int panel_px, active_px, orientation, x, y;
    bool swap_rb;
} viewport_t;
static inline viewport_t viewport(bool lcd,int view,bool test,uint32_t time_ms,int x,int y,bool swap) {
    // Keep the drawing above the lower lip of the 25.4 mm cube, allowing
    // 0.5 mm registration error and one pixel of wear-levelling motion.
    // 88 * 26.855/128 = 18.46 mm; 188 * 23.4/240 = 18.33 mm.
    // The aperture remains stationary. Shift the drawing inside by one physical pixel.
    const int shift[4]={0,1,0,-1};
    unsigned i=(time_ms/45000u)&3u;
    return (viewport_t){lcd?240:128,lcd?188:88,view,x+(test?0:shift[i]),y-(lcd?15:7)+(test?0:shift[(i+1)&3]),swap};
}
// Filter in panel color space. Red and blue can share an accumulator
// since the two extra bits of the blue sum fit in the six-bit green gap.
static inline uint16_t average4(const uint16_t *p) {
    unsigned a=__builtin_bswap16(p[0]), b=__builtin_bswap16(p[1]);
    unsigned c=__builtin_bswap16(p[SIDE]), d=__builtin_bswap16(p[SIDE+1]);
    unsigned rb=((a&0xf81f)+(b&0xf81f)+(c&0xf81f)+(d&0xf81f)+0x1002)>>2;
    unsigned g=((a&0x07e0)+(b&0x07e0)+(c&0x07e0)+(d&0x07e0)+0x0040)>>2;
    return __builtin_bswap16((rb&0xf81f)|(g&0x07e0));
}
static inline void sample_row(uint16_t *dst,int row,const viewport_t *v,bool diagnostic) {
    uint16_t src[SIDE*2];
    int w=v->panel_px,d=v->active_px;
    int margin=(w-d)/2,y=row-margin-v->y;
    memset(dst,0,w*2);
    if(y<0||y>=d)return;
    // Keep the one-pixel calibration frame intact on both panels.
    bool box=w==128&&!diagnostic;
    int span=SIDE-(box?2:1);
    int sy=(y*span+(d-1)/2)/(d-1);
    orbit_scan(src,sy,box?2:1,v->orientation);
    for(int x=0;x<d;x++){
        int index=margin+x+v->x;
        if(index<0||index>=w)continue;
        int sx=(x*span+(d-1)/2)/(d-1);
        uint16_t v16=box?average4(src+sx):src[sx];
        if(v->swap_rb){
            uint16_t c=__builtin_bswap16(v16);
            v16=__builtin_bswap16((c&0x7e0u)|((c>>11)&31u)|((c&31u)<<11));
        }
        if(diagnostic&&((x==d/2&&y>=d/2-5&&y<=d/2+5)||(y==d/2&&x>=d/2-5&&x<=d/2+5)))v16=0xffff;
        dst[index]=v16;
    }
}
