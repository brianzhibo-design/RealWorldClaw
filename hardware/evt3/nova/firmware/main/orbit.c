// Luma, a small tide spirit. Orthographic camera, articulated fins, projected
// facial landmarks and view-space material maps. Coordinates in display pixels.
#include "orbit.h"
#include <math.h>
#include <string.h>
#include <stddef.h>

enum { N=ORBIT_N, S=ORBIT_SCALE };
typedef struct {float x,y;} P;
typedef struct {float x,y,z;} V;
typedef struct {V c,x,y,z;} Pose;
typedef struct {float r,g,b;} C;
typedef uint32_t RGB;
static RGB *frame;
static const float tau=6.283185307179586f;
static inline float sat(float x){return x<0?0:x>1?1:x;}
static inline float sq(float x){return x*x;}
static inline float ease(float x){x=sat(x);return x*x*(3-2*x);}
static inline float smooth(float a,float b,float t){return ease((t-a)/(b-a));}
static inline float pulse(float t,float a,float b,float c,float d){return smooth(a,b,t)*(1-smooth(c,d,t));}
static inline float lerp(float a,float b,float f){return a+(b-a)*f;}
static inline C blend(C a,C b,float t){return (C){lerp(a.r,b.r,t),lerp(a.g,b.g,t),lerp(a.b,b.b,t)};}
static inline C gain(C a,float t){return (C){a.r*t,a.g*t,a.b*t};}
static inline C plus(C a,C b){return (C){a.r+b.r,a.g+b.g,a.b+b.b};}
static inline int u8(float v){return v<0?0:v>=255?255:(int)(v+.5f);}
static inline RGB pack(C a){return (RGB)((u8(a.r)<<16)|(u8(a.g)<<8)|u8(a.b));}
static inline C col(RGB a){return (C){(a>>16)&255,(a>>8)&255,a&255};}
static inline C mix(RGB a,RGB b,float t){return blend(col(a),col(b),sat(t));}
static inline void over(RGB *p,C c,float a){if(a>0)*p=pack(a>=1?c:blend(col(*p),c,a));}
static inline P pos(float x,float y){return (P){x,y};}
static inline P add(P a,P b){return pos(a.x+b.x,a.y+b.y);}
static inline P sub(P a,P b){return pos(a.x-b.x,a.y-b.y);}
static inline P mul(P a,float k){return pos(a.x*k,a.y*k);}
static inline P perp(P a){return pos(-a.y,a.x);}
static inline P dir(float a){return pos(cosf(a),sinf(a));}
static inline P off(P p,P axis,float x,float y){return pos(p.x+x*axis.x-y*axis.y,p.y+x*axis.y+y*axis.x);}
static inline P point(const Pose *f,float x,float y,float z){
    return pos(f->c.x+f->x.x*x+f->y.x*y+f->z.x*z,f->c.y+f->x.y*x+f->y.y*y+f->z.y*z);
}
static Pose pose(P c,float yaw,float pitch,float roll){
    float cy=cosf(yaw),sy=sinf(yaw),cp=cosf(pitch),sp=sinf(pitch),cr=cosf(roll),sr=sinf(roll);
    return (Pose){.c={c.x,c.y,0},.x={cr*cy-sr*sp*sy,sr*cy+cr*sp*sy,-cp*sy},
                  .y={-sr*cp,cr*cp,sp},.z={cr*sy+sr*sp*cy,sr*sy-cr*sp*cy,cp*cy}};
}
static inline int low(float a){return a<0?0:a>=240?N:(int)(a*S);}
static inline int high(float a){return a<0?0:a>=240?N:(int)(a*S)+1;}
static inline float unit(int x){return (x+.5f)*(1.f/S);}
#define PIXELS(center,dx,dy) \
 int x0=low((center).x-(dx)),x1=high((center).x+(dx)),y0=low((center).y-(dy)),y1=high((center).y+(dy)); \
 for(int py=y0;py<y1;py++)for(int px=x0;px<x1;px++)
#define PIX (frame+py*N+px)

static void glow(P p,float r,RGB color,float f){
    if(f<=0||r<=0)return;
    C c=gain(col(color),f);float inv=1.f/(r*r);
    PIXELS(p,r,r){
        float q=(sq(unit(px)-p.x)+sq(unit(py)-p.y))*inv;
        if(q>=1)continue;
        float a=1-sqrtf(q); *PIX=pack(plus(col(*PIX),gain(c,a*a*a)));
    }
}
static void oval(P p,P u,float w,float h,RGB color,float opacity){
    if(w<.04f||h<.04f||opacity<.001f)return;
    float kx=1/w,ky=1/h,feather=(w<h?w:h)*S*.72f;C c=col(color);
    float rx=fabsf(u.x*w)+fabsf(u.y*h)+1,ry=fabsf(u.x*h)+fabsf(u.y*w)+1;
    PIXELS(p,rx,ry){
        float a=unit(px)-p.x,b=unit(py)-p.y;
        float d=1-sq((a*u.x+b*u.y)*kx)-sq((b*u.x-a*u.y)*ky);
        over(PIX,c,sat(.5f+feather*d)*opacity);
    }
}
static void dot(P p,float r,RGB c,float f){oval(p,pos(1,0),r,r,c,f);}
static void spark(P p,float r,RGB color,float f){
    if(r<=.01f||f<=.001f)return;
    glow(p,3*r,color,f*.65f);
    float k=1/r;
    PIXELS(p,r+1,r*1.32f+1){
        float a=fabsf(unit(px)-p.x)*k,b=fabsf(unit(py)-p.y)*k*.76f;
        float d=1-a-b-4.6f*a*b;
        over(PIX,mix(color,0xffffff,.9f*d),sat(.5f+r*S*.63f*d)*f);
    }
}
static void stroke(P a,P b,float r,RGB rgb,float opacity){
    P v=sub(b,a),p=mul(add(a,b),.5f);float k=1/(sq(v.x)+sq(v.y)+1.e-6f);C c=col(rgb);
    PIXELS(p,fabsf(v.x)*.5f+r+1,fabsf(v.y)*.5f+r+1){
        float x=unit(px)-a.x,y=unit(py)-a.y,t=sat((x*v.x+y*v.y)*k);
        float d=sqrtf(sq(x-v.x*t)+sq(y-v.y*t));
        over(PIX,c,sat(.5f+S*(r-d))*opacity);
    }
}
static inline P curve(P a,P b,P c,float t){
    return add(mul(a,sq(1-t)),add(mul(b,2*t*(1-t)),mul(c,t*t)));
}
static void arc(P a,P b,P c,float width,RGB color,float opacity){
    P old=a;
    for(int i=1;i<=12;i++){
        P p=curve(a,b,c,i/12.f);stroke(old,p,width,color,opacity);old=p;
    }
}

// Soft pearl with an aquamarine bounce light below and violet edge dispersion.
enum {PEARL,BELLY,FOOT,PAW};
static C shell(float x,float y,float z,int material){
    float light=sat(.61f*z-.58f*y-.36f*x+.20f);
    float edge=sq(1-z),water=sat(.32f+.75f*y+.27f*x);
    C base=blend(col(0x6462bf),col(0x7cdff2),light);
    base=blend(base,col(0xf3fbff),smooth(.33f,1.11f,light));
    base=blend(base,col(0xb4a6ff),.29f*sat(2*x-y-.5f));
    base=blend(base,col(0x50d9fa),water*(1-.80f*z));
    if(material==BELLY){
        base=blend(base,mix(0x265cab,0x55ebed,light),.78f);
        float bib=1.6f*sq(x)+2.0f*sq(y-.1f);
        base=blend(base,col(0xdffaff),smooth(1.1f,.72f,bib)*z);
        base=gain(base,.45f+.55f*smooth(-.40f,.5f,y));
    }
    if(material==FOOT||material==PAW){
        base=blend(base,mix(0x4f75ce,0xadfafa,light),material==FOOT?.60f:.32f);
    }
    base=blend(base,mix(0x7d79f7,0x23dafa,-y+.7f),sat(edge*2.1f));
    if(material==PEARL)base=blend(base,col(0x58c3fa),.48f*smooth(-.33f,-.84f,y));
    float shine=sq(sat(.53f-y*.51f-x*.27f));
    return plus(base,(C){48*edge*shine,88*edge,82*edge+12*shine});
}
static void ball(P p,P u,float w,float h,int material){
    float kx=1.f/w,ky=1.f/h,feather=S*.61f*(w<h?w:h);
    float fringe=material==PEARL?11:1;
    PIXELS(p,w+h*fabsf(u.y)+fringe,h+w*fabsf(u.y)+fringe){
        float a=unit(px)-p.x,b=unit(py)-p.y;
        float x=(a*u.x+b*u.y)*kx,y=(b*u.x-a*u.y)*ky;
        if(material==PEARL)x*=1-.091f*y;
        float q=1-x*x-y*y;
        float alpha=.5f+q*feather;
        if(material==PEARL&&q<.025f&&q>-.33f){
            // Thin turquoise scatter at the edge, fading to pure black.
            float a=sat(1+3.05f*q);
            *PIX=pack(plus(col(*PIX),gain((C){13,60,91},a*a*a)));
        }
        if(alpha<=0)continue;
        float z=q<0?0:sqrtf(q);
        over(PIX,shell(x,y,z,material),alpha);
    }
}
// A curved leaf-like fin, thicker at the root. The tip lags the head.
enum {EAR,WING};
static void fin(P a,P b,float width,float bend,int kind,float shine){
    P v=sub(b,a);float len=sqrtf(sq(v.x)+sq(v.y));
    if(len<1)return;
    P axis=mul(v,1/len),normal=perp(axis),p=mul(add(a,b),.5f);
    float margin=width+fabsf(bend)+1,inv_len=1/len;
    PIXELS(p,fabsf(v.x)*.5f+margin,fabsf(v.y)*.5f+margin){
        float x=unit(px)-a.x,y=unit(py)-a.y;
        float t=(x*axis.x+y*axis.y)*inv_len;
        if(t<=0||t>=1)continue;
        float bulge=4*t*(1-t);
        float mid=bend*bulge;
        float e=(x*normal.x+y*normal.y-mid);
        float w=width*sqrtf(bulge)*(1.26f-.63f*t);
        float coverage=.5f+(w-fabsf(e))*S;
        if(coverage<=0)continue;
        float n=e/(w+.001f);
        float depth=sat(1-n*n);
        float rim=sq(1-depth);
        float lit=sat(.53f+.44f*depth+.27f*n*normal.x-.35f*n*normal.y);
        C c=blend(col(0x2153bb),col(0x18e3ed),smooth(.05f,.68f,t));
        c=blend(c,col(0x9d77ff),smooth(.62f,1,t)*.91f);
        c=gain(c,.48f+.53f*lit);
        if(kind==EAR){
            c=blend(col(0x6ccdf6),col(0xe3fffb),lit);
            float inside=smooth(.78f,.6f,fabsf(n-.04f))*pulse(t,.16f,.32f,.795f,.94f);
            C inn=blend(col(0x6747bd),col(0x8e96f9),sat(.08f+.82f*t+.3f*n));
            inn=blend(inn,col(0xffb4b0),smooth(.32f,.89f,t));
            c=blend(c,inn,inside);
            c=blend(c,col(0x38e0f7),rim*.79f);
            c=blend(c,col(0xffd681),smooth(.91f,1.01f,t));
        }else {
            c=plus(c,gain((C){63,54,40},sq(depth)*t));
            c=plus(c,gain((C){50,82,99},.56f*rim+smooth(.18f,0,fabsf(n+.30f))*t));
        }
        c=plus(c,gain((C){36,69,85},rim*shine));
        over(PIX,c,coverage);
    }
}
// Sweep a bioluminescent plume along a curved spine. The outer part of
// the curl picks up the movement of the hips later than the root.
static void plume(P body,float k,float sleep,float bounce){
    P c=add(body,pos(45,-2.5f+3*sinf(2*k-.85f)));
    float wave=sinf(k*2-1.5f),flick=.135f*sinf(3*k-.80f)+.15f*wave+.23f*sleep;
    P u=dir(flick);
    float swell=1+.045f*sinf(3*k)-.10f*sleep-.005f*bounce;
    glow(add(c,pos(25,11)),43,0x1850dc,.32f);
    PIXELS(c,62,61){
        float a=unit(px)-c.x,b=unit(py)-c.y;
        float x=a*u.x+b*u.y,y=(b*u.x-a*u.y)/swell;
        if(y<0&&x<0)continue;
        float f=x/(fabsf(x)+fabsf(y)+.001f);
        float ang=(y>=0?1-f:f-1);
        float t=(1.81f-ang)*.402f;
        if(t<=0||t>=1)continue;
        float end=smooth(.63f,1,t);
        float radius=32+7*t+4*wave*end+7*end;
        float w=(10+12*smooth(.08f,.65f,t))*(1-end*end)*smooth(0,.22f,t);
        float dist=sqrtf(x*x+y*y)-radius;
        float opacity=.5f+(w-fabsf(dist))*S;
        if(opacity<=0){
            float h=1+(w-fabsf(dist))*.105f;
            if(h>0)*PIX=pack(plus(col(*PIX),gain((C){18,48,82},h*h*h*sat(w*.15f))));
            continue;
        }
        float n=dist/(w+.5f/S),edge=sq(n*n);
        float lit=sat(1-sq(.86f*n+.29f));
        C color=blend(mix(0x4546b3,0x9d65f1,lit),mix(0x087bdb,0x52f8ff,lit),smooth(.16f,.84f,t));
        float stripe=t*.82f+.064f*n+.030f*wave;
        float streak=pulse(stripe,.40f,.44f,.45f,.50f)+pulse(stripe,.52f,.55f,.56f,.61f);
        color=blend(color,col(0xf2fff9),.42f*lit*streak);
        color=blend(color,mix(0x7bdcff,0xffffdb,lit),smooth(.61f,.77f,stripe));
        color=plus(color,gain((C){33,86,113},edge+.3f*sq(1-fabsf(n+.32f))));
        color=gain(color,.55f+.45f*smooth(.04f,.49f,t));
        over(PIX,color,opacity);
    }
}
static void gaze(P center,P u,float w,float h,float dx,float dy,float closure,float joy,float concern,int side){
    float open=1-closure;
    P p=off(center,u,0,1.5f*closure);
    if(open>.085f){
        float scale=1/(h*open);
        // Iris, liquid rim, a dark pupil and two reflected softboxes.
        PIXELS(p,w+7,h+8){
            float a=unit(px)-p.x,b=unit(py)-p.y;
            float x=(a*u.x+b*u.y)/w,y=(b*u.x-a*u.y)*scale;
            float d=1-x*x-y*y;
            float alpha=.5f+d*S*(w*.52f)*open;
            if(alpha<=0)continue;
            float ix=x-dx,iy=y-dy;
            float r=sq(ix)+sq(iy+.04f);
            C c=blend(col(0x151038),col(0x05234d),sat((y+1)*.6f));
            float band=smooth(.32f,.88f,r)*smooth(1.08f,.62f,r)*smooth(-.1f,.67f,iy);
            c=blend(c,blend(col(0x726cff),col(0x31e6ef),sat(iy-.08f)),band);
            c=blend(c,col(0x080a29),smooth(.55f,.26f,r));
            c=plus(c,gain((C){48,37,85},smooth(.62f,.03f,sq(ix+.22f)+sq(iy+.67f))));
            c=blend(c,col(0x131b47),smooth(.14f,.012f,d));
            over(PIX,c,alpha);
        }
        if(open>.30f){
            float ox=dx*w,oy=dy*h;
            oval(off(p,u,ox-4,open*(oy-6)),u,4.6f,4.25f*open,0xffffff,1);
            dot(off(p,u,ox+4,open*(oy+2.6f)),1.85f*open,0xb7faff,1);
            dot(off(p,u,ox+6,open*(oy-4.7f)),.98f*open,0xfff5df,.95f);
            dot(off(p,u,ox-3.3f,open*(oy+10.6f)),1.14f*open,0x64fff6,.86f);
        }
    }
    if(closure>.44f){
        float width=w*.77f;
        float curve_h=4.1f-12.0f*joy;
        arc(off(p,u,-width,-side*concern*3),off(p,u,0,curve_h*1.75f),off(p,u,width,side*concern*3),
            2.05f,0x162249,smooth(.44f,.8f,closure));
    }
    if(concern>.02f){
        arc(off(p,u,-8,-22-side*3),off(p,u,0,-24),off(p,u,8,-22+side*3),1.65f,0x3b548f,concern);
    }
}
static void blush(P p,P u,float h){
    PIXELS(p,16,10){
        float x=unit(px)-p.x,y=unit(py)-p.y;
        float d=1-sq((x*u.x+y*u.y)/15)-sq((y*u.x-x*u.y)/8);
        if(d<=0)continue;
        over(PIX,col(0xff6287),d*(.67f+.38f*h));
    }
    for(int i=-1;i<=1;i++)dot(off(p,u,i*4.2f,1.0f-fabsf((float)i)),.95f,0xffede0,.96f);
}
static void mouth(P p,P u,float spoken,float surprise,float joy,float concern,float asleep){
    RGB ink=0x292049;
    float o=sat(spoken+joy*.7f+surprise);
    float w=6.4f+joy*3.1f-concern*1.5f;
    float h=1+o*7.6f;
    P m=off(p,u,0,1.2f+o*2);
    if(o>.07f){
        oval(m,u,w,h,ink,1);
        if(o>.32f)oval(off(m,u,0,h*.39f),u,w*.70f,h*.39f,0xff878c,.98f);
    }
    float smile=(1-o)*(3-5*concern-2*asleep);
    for(int d=-1;d<=1;d+=2)
        arc(off(p,u,d*(w+2),-.6f-o*1.3f),off(p,u,d*w*.56f,2*smile+1),off(p,u,0,.1f),1.24f,ink,sat(1.25f-o));
    oval(off(p,u,0,-4),u,2.5f,1.38f,0x293061,.93f);
}
static void cluster(P p,float r,float shine,float t){
    glow(p,r*3.2f,0xff7714,.55f*shine);
    spark(p,r,0xffb43a,shine);
    dot(p,2.03f*shine,0xffffec,shine);
    if(shine>.3f)for(int i=0;i<3;i++){
        P d=dir(i*2.14f+t*2);
        dot(add(p,mul(d,r*(1.32f+.23f*i))),(.7f+i*.25f)*shine,0xffdb87,shine);
    }
}

typedef struct {float weight[7];float clock,elapsed,sound;uint32_t last;int state;bool start;} Motion;
static Motion motion;
static void advance(uint32_t ms,int state,int level){
    Motion *m=&motion;
    if((unsigned)state>=7)state=0;
    uint32_t dt=ms-m->last;
    if(!m->start||dt>3000){
        memset(m,0,sizeof(*m));m->start=true;m->weight[state]=1;m->state=state;
        m->clock=(ms%120000u)*.001f;dt=0;
    }
    if(m->state!=state){m->elapsed=0;m->state=state;}
    float delta=dt*.001f,k=1/(1+delta*9.5f);k=1-k*k;
    for(int i=0;i<7;i++)m->weight[i]=lerp(m->weight[i],i==state?1:0,k);
    m->sound=lerp(m->sound,sat(level*.013f),k);
    m->clock+=delta;
    if(m->clock>=120)m->clock-=120;
    m->elapsed+=delta;if(m->elapsed>120)m->elapsed-=120;
    m->last=ms;
}
static void creature(float t,bool connected){
    const float *s=motion.weight;
    float hear=s[1],think=s[2],talk=s[3],yes=s[4],sad=s[5],sleep=s[6],awake=1-sleep;
    float k=t*tau/8;
    float time=t-8*floorf(t/8);
    float breathe=sinf(k*3-.43f);
    float blink=pulse(time,.84f,.937f,.999f,1.13f)+pulse(time,4.22f,4.32f,4.38f,4.52f)
        +pulse(time,6.54f,6.63f,6.69f,6.82f)*(1-s[0]);
    float delight=s[0]*pulse(time,5.92f,6.17f,6.42f,6.66f);
    float left=pulse(time,1.08f,1.39f,2.27f,3.02f);
    float right=pulse(time,3.02f,3.65f,4.61f,5.35f);
    float look_l=pulse(time,.95f,1.13f,2.18f,2.82f);
    float look_r=pulse(time,2.86f,3.21f,4.48f,5.1f);
    float follow=s[0]+.47f*hear;
    float hop=motion.elapsed-2*floorf(motion.elapsed/2);
    float spring=yes*(pulse(hop,.20f,.46f,.49f,.89f)-.34f*pulse(hop,0,.15f,.17f,.31f)+.12f*pulse(hop,.85f,1.03f,1.08f,1.28f));
    float twinkle=sinf(k*5),curious=follow*left+.7f*hear;
    float yawn=sleep*pulse(time,2.1f,2.6f,2.85f,3.51f);
    float bounce=awake*(5.8f*sinf(2*k-.28f)+1.24f*breathe)-spring*13.3f+1.8f*sleep*breathe;
    float yaw=follow*(.39f*right-.46f*left+.058f*sinf(k))-.33f*think+.19f*hear;
    float lift=awake*(pulse(time,4.34f,4.95f,5.50f,6.06f)*follow)+hear*.28f;
    float pitch=follow*(.16f*left+.14f*right+.25f*pulse(time,2,2.88f,3.12f,3.95f)-.23f*lift)-.20f*sleep+.33f*think-.17f*sad+.034f*talk*sinf(k*12);
    float roll=follow*(.227f*left-.145f*right)+.041f*sinf(2*k+.5f)+.24f*hear-.15f*think+.11f*sleep-.086f*sad;
    float nod=3.2f*talk*sinf(k*6)+2.6f*hear*motion.sound;
    P body=pos(116+4.8f*sinf(k-.46f)+follow*(5*right-5*left),168+bounce+2*sleep);
    P head=pos(116+5.0f*sinf(k)+follow*(9*right-8*left)+3*hear,
               105+bounce+9*sleep+5*sad-.92f*breathe+nod);
    Pose pose3=pose(head,yaw,pitch,roll);
    P u=dir(roll),v=pos(1,0);
    float longbreath=.8f*breathe;
    // The caudal fin follows the body with two distinct phase delays.
    plume(body,k,sleep,spring);
    // A handful of bioluminescent motes, drifting well inside the aperture.
    for(int i=0;i<6;i++){
        float a=k+i*1.71f;
        P p=pos(120+(i%2?1:-1)*(88+10*cosf(a)),77+(i/2)*54+13*sinf(a));
        float f=.47f+.42f*sinf(2*k+i*2.12f);
        if(i==2||i==5)spark(p,2.4f+f,0x5cf4ff,f*.86f);
        else dot(p,1.44f,0x86faff,f);
    }
    for(int d=-1;d<=1;d+=2){
        P fp=add(body,pos(d*18,25+2*sinf(2*k+d)-6*sleep));
        ball(fp,dir(d*.30f),12.5f,14,FOOT);
        P wing=add(body,pos(d*20,-8));
        fin(wing,add(wing,pos(d*36,2+9*sinf(k*4+d*.14f)+9*sleep)),10,-d*3,WING,.93f);
    }
    ball(body,v,35+longbreath,33+longbreath,BELLY);
    for(int d=-1;d<=1;d+=2){
        float twitch=pulse(time,1.42f,1.54f,1.58f,1.89f)+pulse(time,1.97f,2.06f,2.08f,2.3f);
        float f=sinf(k*3+d*.32f-.86f)*4.7f;
        float tilt=(10+7*motion.sound)*hear+8*yes+(d==1?9*twitch:0)+f;
        float droop=54*sleep+37*sad;
        P a=point(&pose3,d*33,-16,-5);
        P b=point(&pose3,d*(72-.65f*tilt+droop*.34f),-76+.68f*f+droop-tilt*.36f,-11);
        if(b.y<12)b.y=12+.24f*(b.y-12);
        fin(point(&pose3,d*34,-12,-13),point(&pose3,d*(83+f*.44f),-31+droop*.61f+f,-10),12,d*7,WING,.85f);
        fin(a,b,21,-d*(8-.10f*tilt),EAR,1);
        glow(b,17,0x75e9fe,.46f);
    }
    // The head is a pearl ellipsoid. Face points sit on its near hemisphere.
    ball(head,u,64.8f,52.7f+.55f*longbreath,PEARL);
    float smile=delight+yes*(.18f+.82f*pulse(hop,.15f,.35f,1.13f,1.39f));
    for(int d=-1;d<=1;d+=2){
        P p=point(&pose3,43*d,19.5f,35);
        blush(p,u,yes+.2f*curious);
    }
    for(int d=-1;d<=1;d+=2){
        float closure=sat(blink*awake+sleep+smile);
        float dx=follow*(look_r-look_l)*.23f-.14f*think+.12f*hear;
        float dy=-.22f*think-.095f*curious+.125f*sad;
        P eye=point(&pose3,26.8f*d+dx*10,3+dy*4,47);
        float size=1+.06f*curious-.085f*sad;
        gaze(eye,u,14.f*size*(1-.17f*d*yaw),17.3f*size,dx,dy,closure,smile,sad,d);
    }
    P mouth_p=point(&pose3,0,18.8f,51.3f);
    float phrase=talk*(.12f+.63f*sq(sinf(15*k))+.24f*sq(sinf(9*k+.9f)))
                 *(.18f+.82f*smooth(-.98f,-.46f,sinf(5*k)));
    mouth(mouth_p,u,phrase+yawn,curious*.27f+.27f*motion.sound*hear,smile,sad,sleep);
    // A small lozenge of amber above the brow and a pair of luminous freckles.
    P crest=point(&pose3,0,-29,43);
    spark(crest,6.8f,0xf6972b,1);
    for(int d=-1;d<=1;d+=2)dot(off(crest,u,d*9,-2),1.35f,0xffaa39,.98f);
    P paw_tip=head;
    for(int d=-1;d<=1;d+=2){
        float reach=(d>0?lift:think);
        P paw=add(body,pos(d*(20+19*reach+17*spring+3*sinf(2*k-.6f)),5-14*reach-8*spring+2.8f*sinf(2*k+d*.41f-1)));
        if(d==1)paw_tip=add(paw,pos(6,-17));
        ball(paw,dir(-d*(.67f-.8f*reach)),10.7f,14.6f,PAW);
        if(reach>.13f)oval(add(paw,pos(d*1.2f,-1)),v,4.8f,5.5f,0xff9a94,.84f*reach);
    }
    float strength=(.84f+.15f*twinkle)*(connected?1:.81f);
    P heart=add(body,pos(0,8+.7f*breathe));
    cluster(heart,6.9f,strength,k);
    // A single firefly leads the eye and flies from left to right in an arc.
    float f=pulse(time,.61f,1.05f,5.73f,6.02f)*follow;
    float travel=smooth(1.56f,4.28f,time);
    float climb=pulse(time,1.66f,2.54f,3.45f,4.19f);
    P mote=pos(19+198*travel+3*cosf(k*5),92-74*climb+4*sinf(3*k));
    float meet=smooth(4.16f,5.06f,time);
    mote=add(mul(mote,1-meet),mul(paw_tip,meet));
    float home=smooth(5.44f,5.99f,time);
    mote=add(mul(mote,1-home),mul(heart,home));
    if(f>.001f){
        glow(mote,32,0xff9824,f*.39f);
        glow(mote,19,0xff7315,f*.84f);
        for(int d=-1;d<=1;d+=2){
            float wing=.75f+.42f*sinf(k*36);
            oval(add(mote,pos(d*4.3f,-3.0f*wing)),dir(-d*.81f),4.25f,2.32f*wing,0xffefbc,.90f*f);
        }
        dot(mote,4.2f,0xff9c0d,f);dot(mote,2.59f,0xfff4aa,f);
        dot(add(mote,pos(0,-.68f)),1.55f,0xfffffa,f);
    }
    float warm=follow*pulse(time,5.72f,6.04f,6.16f,6.83f);
    glow(heart,34,0xfa8d29,warm*.74f);
    if(warm>0)for(int i=0;i<5;i++){
        float a=i*1.25664f-.33f;
        spark(add(heart,mul(dir(a),17+24*smooth(5.73f,6.8f,time))),3.68f,0xffcc52,warm);
    }
    if(think>.025f)for(int i=0;i<3;i++){
        float phase=k*4-1.2f*i;
        P p=add(head,pos(-24+i*14,-65-5*sinf(phase)));
        glow(p,9,0xff9d25,.47f*think);
        dot(p,2.6f+.55f*sinf(phase),0xffde89,think);
    }
    if(yes>.02f)for(int i=0;i<5;i++){
        float a=i*1.25664f+.12f;
        spark(add(head,pos(90*cosf(a),74*sinf(a))),3.5f+1.5f*sinf(a+k*6),0xffc052,.94f*yes);
    }
    if(sad>.02f){
        P drop=point(&pose3,45,21+4*sinf(k*3),33);
        oval(drop,u,3,4.6f,0x258cda,.93f*sad);dot(add(drop,pos(1,-2)),1,0xfffeff,sad);
    }
}

static void calibration(void){
    const RGB colors[4]={0xff0000,0x00ff00,0x0000ff,0xffffff};
    for(int i=0;i<4;i++)dot(pos(i%2?215:24,i/2?215:24),17,colors[i],1);
    stroke(pos(92,78),pos(92,164),6,0xffffff,1);
    stroke(pos(92,78),pos(151,78),6,0xffffff,1);
    stroke(pos(92,115),pos(129,115),6,0xffffff,1);
    for(int i=0;i<N;i++)for(int j=0;j<S;j++)
        frame[i*N+j]=frame[i*N+N-1-j]=frame[i+N*j]=frame[i+N*(N-1-j)]=0xffffff;
}
void orbit_frame(uint8_t *surface,uint32_t ms,int state,int level,bool link,bool test){
    frame=(RGB *)(void *)surface;
    memset(frame,0,ORBIT_BYTES);
    advance(ms,state,level);
    if(test)calibration();else creature(motion.clock,link);
}
void orbit_scan(uint16_t *pixels,int y,int rows,int orientation){
    for(int v=y;v<y+rows;v++)for(int u=0;u<SIDE;u++){
        int a=(orientation&4)?239-u:u,b=v;
        if(orientation&1){int tmp=a;a=b;b=239-tmp;}
        if(orientation&2){a=239-a;b=239-b;}
        RGB c=frame[(b*S)*N+a*S];unsigned val=((c>>8)&0xf800)|((c>>5)&0x07e0)|((c>>3)&31);
        *pixels++=__builtin_bswap16((uint16_t)val);
    }
}
#if !defined(ESP_PLATFORM)
void orbit_rgb(uint8_t *out){
    for(int i=0;i<N*N;i++){RGB c=frame[i];*out++=c>>16;*out++=c>>8;*out++=c;}
}
void orbit_reset(void){memset(&motion,0,sizeof(motion));}
#endif

// Native 18x18 Glass Studio geometry. Keep all 18 cells inside the Prism viewport.
// The caller validates artwork once, before handing it over to the display task.
void orbit_portrait(uint8_t *surface,uint32_t ms,int state,int level,bool link,const portrait_t *art){
    static const RGB palette[]={0,0xeefaff,0x62cafa,0x4177ff,0xbe94ff,0xfa77a7,0xffac51,0xffe88c,0x63efc4,0x249e9a};
    static int previous=-1;
    static uint32_t entry;
    if(previous!=state){entry=ms;previous=state;}
    frame=(RGB *)(void *)surface;
    memset(frame,0,ORBIT_BYTES);
    float t=(ms%60000)*.001f,breath=sinf(t*tau/3.f),kick=0;
    if(state==4)for(int i=0;i<art->bytes[4];i++){
        uint32_t age=(ms-entry)-beat(art,i);
        if(age<360)kick=fmaxf(kick,sinf(age*(tau/720)));
    }
    int key=state==4?2:state>=1&&state<=3?1:0;
    float alpha=state==6?.23f:.87f+.08f*breath+.05f*kick;
    float x0=21+(state==5?3*sinf(31*t):0);
    float y0=21+3*breath-7*kick+(state==6?6:0);
    for(int j=0;j<18;j++)for(int i=0;i<18;i++){
        uint8_t value=art->bytes[ART_FIRST+ART_PIXELS*key+j*18+i];
        if(!value||value>9)continue;
        C c=gain(col(palette[value]),alpha);
        if(state==5)c=blend(c,col(0xff596f),.49f);
        RGB color=pack(c);
        int x=(int)(x0+.5f)+11*i,y=(int)(y0+.5f)+11*j;
        for(int row=y*S;row<(y+11)*S;row++)
            for(int px=x*S;px<(x+11)*S;px++)frame[row*N+px]=color;
    }
    if(state==1||state==3){
        for(int i=-3;i<=3;i++){
            float amp=state==1?.25f+.75f*sat(level*.01f):1;
            float dy=1.7f+amp*(.5f+.5f*sinf(10*t+i*1.5f))*5;
            stroke(pos(120+11*i,229-dy),pos(120+11*i,229+dy),1.8f,state==1?0x62cafa:0xbe94ff,1);
        }
    }else if(state==2){
        for(int i=0;i<5;i++)dot(pos(86+17*i,230),3,0x62cafa,.54f+.46f*cosf(6*t-i*1.2f));
    }else if(state==4){
        spark(pos(22,20),4+9*kick,0x63efc4,.45f+.55f*kick);
        spark(pos(219,213),3+7*kick,0xffe88c,.45f+.55f*kick);
    }else if(state==5){
        stroke(pos(120,220),pos(120,228),2,0xff596f,1);dot(pos(120,234),2,0xff596f,1);
    }else if(state==0&&link)dot(pos(120,230),2.6f,0x63efc4,.66f+.30f*breath);
}
