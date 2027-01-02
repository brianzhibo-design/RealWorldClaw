// 8 seconds of the same idle action at a higher sampling density for review.
#include <stdio.h>
#include "orbit.h"
_Alignas(4) static uint8_t field[ORBIT_BYTES],rgb[ORBIT_N*ORBIT_N*3];
int main(void) {
    for(int frame=0;frame<240;frame++) {
        orbit_frame(field,(frame*1000+15)/30,0,0,true,false);
        orbit_rgb(rgb);
        if(fwrite(rgb,1,sizeof rgb,stdout)!=sizeof rgb)return 1;
    }
    return 0;
}
