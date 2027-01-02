// Deterministic two-sided maze routing. Internal layers reserved for solid planes.
// Distances in 0.1 mm, rounded only at route endpoints, obstacles kept at original coordinates.
#include <algorithm>
#include <cmath>
#include <iostream>
#include <fstream>
#include <vector>
#include <queue>
#include <map>
#include <set>
#include <string>
#include <tuple>
#include <sstream>
using namespace std;
constexpr int W=861,H=861,S=W*H,A=S*2;
constexpr double width[]={.15,.25,.45};
struct Mask{short m[3];};
Mask mask[A];short holes[S];int cost[A],prevpt[A];unsigned short iter[A],closed[A],epoch;
vector<string> names{"","-"};map<string,int> idx;
int id(string n){if(n=="-")return -1; if(!idx[n]){idx[n]=names.size();names.push_back(n);}return idx[n];}
int point(double x,double y){return int(round(x*10))+W*int(round(y*10));}
int X(int p){return p%W;}int Y(int p){return p%S/W;}
void put(short& a,int n){if(a==0)a=n;else if(a!=n)a=-1;}
void obstacle(int net,int layer,double x,double y,double ex,double ey,double r,bool rect,bool pad=false,bool hv=false){
 double dl=ex-x,dh=ey-y,q=dl*dl+dh*dh;
 double g=hv?.41:.141;
 int lx=max(0,int((min(x,ex)-r-g-.32)*10)),hx=min(W-1,int(ceil((max(x,ex)+r+g+.32)*10)));
 int ly=max(0,int((min(y,ey)-r-g-.32)*10)),hy=min(H-1,int(ceil((max(y,ey)+r+g+.32)*10)));
 for(int j=ly;j<=hy;j++)for(int i=lx;i<=hx;i++){
  double a=i*.1,b=j*.1,f=q?clamp(((a-x)*dl+(b-y)*dh)/q,0.,1.):0.;
  double dx=rect?max({0.,x-a,a-ex}):a-x-f*dl,dy=rect?max({0.,y-b,b-ey}):b-y-f*dh;
  double d=sqrt(dx*dx+dy*dy)-r;
  int t=i+j*W;
  if(d<.275+g)put(holes[t],(pad&&d<.335)?-1:net);
  for(int k=2;k>=0 && d<g+width[k]/2;k--){
    if(layer!=1)put(mask[t].m[k],net);
    if(layer!=0)put(mask[t+S].m[k],net);
  }
 }
}
void markvia(int n,double x,double y,double d=.55){obstacle(n,2,x,y,x,y,d/2,false,true);}
Mask base[A];short baseH[S];
void fixed(){


 for(double x:{31.275,32.725})for(double y:{10.625,12.375})
  for(int i=point(x-.6,y);i<=point(x+.6,y);i++) for(int j=-7;j<=7;j++) {
   int t=i+j*W;
   if(abs(X(t)*.1-x)<.47&&abs(Y(t)*.1-y)<.67)holes[t]=-1;
  }
 ifstream in("build/router.in");string op,n;
 while(in>>op>>n){
  int a=id(n);bool hv=false;
  if(op=="k"){
   int t,v;double x,y,r,b;in>>t>>v>>x>>y>>r>>b;
   if(t)obstacle(-1,0,x,y,r,b,0,true);
   else if(v)for(int j=int(10*y)-4;j<=int(10*b)+4;j++)for(int i=int(10*x)-4;i<=int(10*r)+4;i++)holes[i+j*W]=-1;
  }else if(op=="p"){
   string ref;int both,round;double x,y,w,h;in>>ref>>both>>x>>y>>w>>h>>round;
   if(n=="-"){w+=.06;h+=.06;}
   if(ref.find("H")==0&&n=="-")w=h=6.0;
   if(ref=="U4.3") {obstacle(-1,0,42.8,75.11,42.8,75.11,.48,false,true);}
   if(ref=="U4._"){w=h=.44;}
   if(round)obstacle(a,both?2:0,x,y,x,y,w/2,false,true,hv);
   else obstacle(a,both?2:0,x-w/2,y-h/2,x+w/2,y+h/2,0,true,true,hv);
  }else if(op=="v"){double x,y,d;in>>x>>y>>d;markvia(a,x,y,d);}
  else{double w,x,y,u,v;int side;in>>w>>x>>y>>u>>v>>side;obstacle(a,side,x,y,u,v,w/2,false,false,hv);}
 }
}
struct Job{string net,a,b;int n,plane,s,t,rank;double length;bool iso;vector<int> path;string result;int w,age=0;};
struct Entry{int score,g,p;bool operator<(Entry const&o)const{return score!=o.score?score>o.score:g<o.g;}};
const int dirs[]={1,-1,W,-W,W+1,1-W,W-1,-W-1};
int history[A],vh[S];
bool can(int p,int k,int n,Mask* m){return !m[p].m[k]||m[p].m[k]==n;}
bool vcan(int p,int n,short* m){return !m[p%S]||m[p%S]==n;}
bool compatible(const Job& j){
 int a=-1;
 for(int p:j.path){
  if(!can(p,j.w,j.n,mask))return false;
  if((a!=-1&&abs(a-p)==S||a==-1&&j.plane)&&!vcan(p,j.n,holes))return false;
  a=p;
 }
 return true;
}
void commit(Job& j){
 ostringstream out;int i=0,n=j.n;
 auto via=[&](int p){
  double x=X(p)*.1,y=Y(p)*.1;
  out<<"v "<<j.net<<" "<<x<<" "<<y<<"\n";markvia(n,x,y);
 };
 if(j.plane)via(j.path.front());
 while(i+1<(int)j.path.size()){
  int p=j.path[i],d=j.path[i+1]-p;
  if(abs(d)==S){via(p);i++;continue;}
  do{i++;}while(i+1<(int)j.path.size()&&j.path[i+1]-j.path[i]==d);
  int t=j.path[i];
  double x=X(p)*.1,y=Y(p)*.1,xx=X(t)*.1,yy=Y(t)*.1;int l=(p>=S);
  out<<"t "<<j.net<<" "<<width[j.w]<<" "<<x<<" "<<y<<" "<<xx<<" "<<yy<<" "<<l<<"\n";
  obstacle(n,l,x,y,xx,yy,width[j.w]/2,false);
 }
 j.result=out.str();
}
bool route(Job &j,int k,bool soft=false){
 ++epoch;
 priority_queue<Entry> open;
 int n=j.n,start=j.s,end=j.t,tx=X(end),ty=Y(end);
 auto push=[&](int p,int prev,int g){
  if(closed[p]==epoch||(iter[p]==epoch&&cost[p]<=g))return;
  iter[p]=epoch;cost[p]=g;prevpt[p]=prev;
  int ax=abs(X(p)-tx),ay=abs(Y(p)-ty);
  int h=j.plane?0:(10*max(ax,ay)+4*min(ax,ay))+(p>=S?310:0);
  open.push({g+h+(h/2),g,p});
 };
 auto allow=[&](int p){
  int x=X(p),y=Y(p);if((x-430)*(x-430)+(y-430)*(y-430)>422*422)return false;

  return can(p,k,n,soft?base:mask);
 };
 if(!allow(start)||(!j.plane&&!allow(end)))return false;
 push(start,-1,0);
 int limit=j.plane?7000:(soft?350000:160000);
 while(!open.empty()&&limit-->0){
  auto state=open.top();open.pop();
  int p=state.p;if(cost[p]!=state.g||closed[p]==epoch)continue;closed[p]=epoch;int g=state.g;
  bool hole=vcan(p,n,soft?baseH:holes);
  if((!j.plane&&p==end)||(j.plane&&hole)){
   for(int a=p;a!=-1;a=prevpt[a])j.path.push_back(a);
   j.w=k;
   return true;
  }
  for(int i=0;i<8;i++){
   int d=dirs[i],t=p+d;
   if(!allow(t)||t==prevpt[p])continue;
   int bend=(prevpt[p]!=-1&&p-prevpt[p]!=d&&abs(p-prevpt[p])!=S)?19:0;
   push(t,p,g+(i<4?10:14)+bend+history[t]+(soft&&!can(t,k,n,mask)?180:0));
  }
  if(!j.plane&&hole){
   int t=p>=S?p-S:p+S;
   if(allow(t))push(t,p,g+350+vh[t%S]+(soft&&!vcan(t,n,holes)?1800:0));
  }
 }
 return false;
}
int main(int argc,char **argv){
 ifstream src("build/tasks");vector<Job> tasks;Job j;
 double x,y,u,v;
 while(src>>j.net>>j.plane>>x>>y>>u>>v>>j.a>>j.b){
  j.n=id(j.net);j.s=point(x,y);j.t=point(u,v);j.length=hypot(x-u,y-v);
  j.iso=j.net.rfind("F_DI",0)==0||j.net.rfind("F_DO",0)==0;
  j.rank=j.plane?2:j.length<2?1:j.length<15?3:5;
  if(j.net=="PE"||j.net.find("_XI")!=string::npos||j.net.find("_XO")!=string::npos||j.net=="USB_A_VBUS")j.rank=0;
  if(!j.plane && j.length>12 && j.a.rfind("U3.",0)!=0)swap(j.s,j.t);
  tasks.push_back(j);
 }
 int best=100000;
 fixed();copy_n(mask,A,base);copy_n(holes,S,baseH);
 stable_sort(tasks.begin(),tasks.end(),[](Job const&a,Job const&b){return tie(a.rank,a.length)<tie(b.rank,b.length);});
 auto clean=[](){copy_n(base,A,mask);copy_n(baseH,S,holes);};
 for(int run=0;run<(argc>1?atoi(argv[1]):70);run++){
  vector<int> bad;ostringstream err;
  for(int i=0;i<(int)tasks.size();i++){
    auto& j=tasks[i];
    if(j.path.size())continue;
    int k=j.plane||j.iso||j.net.find("AI")!=string::npos||j.net=="ETH_AVDD"?1:0;
    if(j.net=="SPK_P"||j.net=="SPK_N"||j.net=="CARD_V"||j.net=="USB_A_VBUS"||j.net=="PE"||(j.plane&&(j.net=="+3V8"||j.net=="+5V"||j.a.find("1")==1&&X(j.s)<550)))k=2;
    while(k>=0&&!route(j,k))k--;
    if(k>=0)commit(j);
    else{bad.push_back(i);err<<j.net<<" "<<j.a<<" "<<j.b<<" "<<X(j.s)*.1<<" "<<Y(j.s)*.1<<"\n";}
  }
  int failed=bad.size();
  if(failed<best){
   cerr<<run<<" failed "<<failed<<"/"<<tasks.size()<<"\n";
   best=failed;ofstream out("build/router.out");for(auto& j:tasks)if(!j.path.empty())out<<j.result;
   ofstream("build/failed")<<err.str();
  }
  if(!failed)break;
  for(int i:bad){
   auto& j=tasks[i];
   if(!j.plane)swap(j.s,j.t);
   if(!route(j,0,true)){cerr<<"blocked "<<j.net<<" "<<j.a<<" "<<j.b<<"\n"; continue;}
   int last=-1;
   for(int p:j.path){
    if(!can(p,0,j.n,mask))history[p]+=75;
    if((last>=0&&abs(p-last)==S||last==-1&&j.plane)&&!vcan(p,j.n,holes))vh[p%S]+=700;
    last=p;
   }
   clean();commit(j);
   for(int z=0;z<(int)tasks.size();z++){
    auto& old=tasks[z];if(z==i||old.path.empty())continue;
    if(!compatible(old)){old.path.clear();old.age++;}
    else commit(old);
   }
  }
 }
}
