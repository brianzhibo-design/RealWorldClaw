#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
// Differential acceleration in mg. Opt-in only. Tune on the actual enclosure.
typedef struct {
    int32_t last[3];
    uint32_t sample_at,quiet_at,hit_at;
    bool started,armed;
} knock_t;
static inline bool knock_update(knock_t *k,const int32_t a[3],uint32_t t){
    bool gap=!k->started||t-k->sample_at>100;
    int peak=0;
    for(int i=0;i<3;i++){
        int delta=abs(a[i]-k->last[i]);
        if(delta>peak)peak=delta;
    }
    k->sample_at=t;
    memcpy(k->last,a,sizeof(k->last));
    if(gap){k->started=true;k->armed=false;k->quiet_at=t;return false;}
    if(peak<90){
        if(t-k->quiet_at>=240&&t-k->hit_at>=650)k->armed=true;
        return false;
    }
    bool hit=k->armed&&peak>=480;
    k->armed=false;k->quiet_at=t;
    if(hit)k->hit_at=t;
    return hit;
}
