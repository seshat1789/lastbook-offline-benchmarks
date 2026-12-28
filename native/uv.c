/* UV21 reader for the two pinned US model variants. Bit layout and prediction
 * equations ported from the round 26 reference. Stateless between pages.
 * Inputs must pass the outer SHA-256 inventory before use. Little endian. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "endings.h"
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif
#define OK(q) do { if(!(q)) return -__LINE__; } while(0)
typedef unsigned char U8;
typedef uint32_t U;
typedef int32_t I;
typedef uint16_t W;
static U load(const void *p){U a;memcpy(&a,p,4);return a;}
static W word16(const void *p){W a;memcpy(&a,p,2);return a;}
static void put(void *p,U x){memcpy(p,&x,4);}
static void shortput(void *p,W x){memcpy(p,&x,2);}
static int min(int x,int y){return x<y?x:y;}
static int max(int x,int y){return x>y?x:y;}
static int scale(U n){return 31-__builtin_clz(n|1);}
static I unpack(U n){return (I)(n>>1)^-(I)(n&1);}
static double coord(U x){
 U u=x>=2147483648u?x^2147483648u:~x;
 float f;memcpy(&f,&u,4);return f;
}
typedef struct {U8 first[512];W at[257];} Table;
typedef struct {Table t[172+664+26];} Model;
API void *make_model(const U8 *src,U n){
 if(n!=862*512)return NULL;
 Model *b=malloc(sizeof(Model));if(!b)return NULL;
 for(int k=0;k<862;k++){
  Table *r=b->t+k;U sum=0;
  for(int j=0;j<256;j++){
   U f=word16(src);src+=2;r->at[j]=sum;
   if(!f||sum+f>(k<836?8192:4096)){free(b);return NULL;}
   for(U q=(sum+15)>>4;q*16<sum+f;q++)r->first[q]=j;
   sum+=f;
  }
  if(sum!=(k<836?8192:4096)){free(b);return NULL;}
  r->at[256]=sum;
 }
 return b;
}
API void drop_model(void *m){free(m);}
typedef struct {const U8 *p,*end;const Table *t;U state;int bits,nc,bad;} Stream;
static inline void fill(Stream *s){
 if(s->state<(1u<<23)){
  int n=s->state<32768?2:1;
  if(s->end-s->p<n){s->bad=1;s->state=1u<<23;return;}
  s->state=(s->state<<8)|*s->p++;
  if(n==2)s->state=(s->state<<8)|*s->p++;
 }
}
static inline U symbol(Stream *s,int c){
 if((U)c>=(U)s->nc){s->bad=1;return 0;}
 const Table *t=&s->t[c];
 U q=s->state&((1u<<s->bits)-1);
 U v=t->first[q>>4];
 while(t->at[v+1]<=q)v++;
 s->state=(t->at[v+1]-t->at[v])*(s->state>>s->bits)+q-t->at[v];
 fill(s);return v;
}
static U bits(Stream *s,int n){
 U x=0,shift=0,b=s->bits,mask=(1u<<b)-1;
 while(n>(int)b){x|=(s->state&mask)<<shift;s->state>>=b;fill(s);n-=b;shift+=b;}
 int r=b-n;
 x|=((s->state&mask)>>r)<<shift;
 s->state=((s->state>>b)<<r)|(s->state&((1u<<r)-1));fill(s);
 return x;
}
static inline U take(Stream *s,int c){
 U v=symbol(s,c);
 if(s->nc==664){
  if(v<192)return v;
  if(v>=244){int n=v-224;return (1u<<n)|bits(s,n);}
  int n=5+((v-192)>>2);return ((4+(v&3))<<n)|bits(s,n);
 }
 if(s->nc==26){
  if(v<224)return v;
  return (1u<<(v-224))|bits(s,v-224);
 }
 if(v<32)return v;
 int n=2+((v-32)>>3);return ((8+(v&7))<<n)|bits(s,n);
}
static I signval(Stream *s,int c){return unpack(take(s,c));}
static int finish(Stream *s){return s->state==(1u<<23)&&s->p==s->end&&!s->bad;}
static int legacy(Stream *s,int n,U8 *out){
 U x=0,y=0,id[128];
 for(int j=0;j<8;j++){
  U *v=(j&1)?&y:&x;*v+=signval(s,0);put(out+4*j,*v);
 }
 int end=32+14*n;
 for(int i=0;i<n;i++){
  U8 *p=out+32+14*i;
  U a=take(s,1),h=a+take(s,2);
  if(!(i&31))y=0;
  y+=signval(s,3);
  U ht=take(s,4),d=y-(ht>>1);
  shortput(p,a);shortput(p+2,h);shortput(p+4,d);shortput(p+6,d+ht);
  p[8]=symbol(s,5);p[9]=symbol(s,6);
  int ref=symbol(s,7);OK(ref<=i);
  id[i]=ref?id[i-ref]+signval(s,8):take(s,9);put(p+10,id[i]);
  if(a==65535)end+=16;
 }
 for(int j=32+14*n;j<end;j++)out[j]=bits(s,8);
 OK(finish(s));return end;
}
API int index_page(const Model *m,const U8 *src,int bytes,int n,int base,int old,U8 *out){
 OK(m&&bytes>=4&&n>0&&n<=128);
 Stream r={src+4,src+bytes,m->t+(old?836:0),load(src),old?12:13,old?26:172,0};
 Stream *s=&r;
 memset(out,0,32+30*n);
 if(old)return legacy(s,n,out);
 U mx[128],my[128],w[128],h[128];
 U8 left[128];
 for(int i=0;i<n;i++)left[i]=i;
 U lo=bits(s,32);uint64_t spread=1ull+take(s,0);
 my[0]=bits(s,32);
 for(int j=1;j<n;j+=32){
  int level=symbol(s,1);OK(level<=13);
  for(int i=j;i<min(j+32,n);i++)my[i]=my[i-1]+signval(s,2+level);
 }
 int prev=0,last=0,group=0,c=4;
 U id=0;
 int shift=max(0,scale(spread)-5),extent=min(5,max(0,scale(spread)-10));
 for(int j=0;j<n;j++){
  U gap=1+take(s,j?16+5*group+c:36);
  id+=gap;
  group=id<156000?0:id<8000000?1:id<20000000?2:3;
  c=gap<2?0:gap<16?1:gap<512?2:gap<65536?3:4;
  int rem=n-j,rank=0;
  if(rem>1){
   rank=prev+unpack(symbol(s,37+7*c+scale(rem-1)));
   if(rank<0)rank+=rem;
   if(rank>=rem)rank-=rem;
  }
  OK(rank>=0&&rank<rem);
  int i=left[rank],dy=abs(i-last);prev=rank;
  memmove(left+rank,left+rank+1,rem-rank-1);
  int z=symbol(s,72+group);
  int ctx=group*6+min(5,max(0,(base?8:15)-z));
  w[i]=take(s,76+ctx);
  h[i]=take(s,100+group*9+min(8,max(0,scale(w[i])-3)));
  U origin=j?mx[last]-lo:0;
  U upper=symbol(s,136+6*extent+min(2,c)+(dy<13?0:3));
  uint64_t x=((uint64_t)upper<<shift)+bits(s,shift)+origin;
  mx[i]=lo+(U)(x<spread?x:x-spread);
  U8 *p=out+32+14*i;p[8]=z;p[9]=30;put(p+10,id);
  last=i;
 }
 OK(finish(s));
 int pos=32+14*n;
 for(int j=0;j<n;j+=32){
  U ax=~0u,ay=~0u;
  for(int i=j;i<min(n,j+32);i++){
   mx[i]-=w[i]>>1;my[i]-=h[i]>>1;
   if(mx[i]<ax)ax=mx[i];if(my[i]<ay)ay=my[i];
  }
  put(out+(j>>2),ax);put(out+(j>>2)+4,ay);
  for(int i=j;i<min(n,j+32);i++){
   U8 *p=out+32+i*14;U x=mx[i],y=my[i];
   if(x-ax>=65535||(uint64_t)(x-ax)+w[i]>65535||(uint64_t)(y-ay)+h[i]>65535){
    shortput(p,65535);shortput(p+2,pos);
    put(out+pos,x);put(out+pos+4,x+w[i]);put(out+pos+8,y);put(out+pos+12,y+h[i]);pos+=16;
   }else{
    shortput(p,x-ax);shortput(p+2,x+w[i]-ax);
    shortput(p+4,y-ay);shortput(p+6,y+h[i]-ay);
   }
  }
 }
 return pos;
}
static int box(const U8 *page,int len,int i,U b[4]){
 const U8 *p=page+32+14*i;
 if(word16(p)==65535){
  int ov=word16(p+2);OK(ov>0&&ov+16<=len);
  for(int j=0;j<4;j++)b[j]=load(page+ov+4*j);
 }else{
  const U8 *a=page+(i>>5)*8;
  for(int j=0;j<4;j++)b[j]=load(a+(j>>1)*4)+word16(p+j*2);
 }
 return 1;
}
API int select_rows(const U8 *ix,int len,int n,const double *q,U8 *hits){
 OK(n>0&&n<=128&&len>=32+14*n);
 int count=0;
 for(int i=0;i<n;i++){
  if(ix[40+14*i]>q[4])continue;
  U b[4];OK(box(ix,len,i,b)>0);
  if(coord(b[0])<=q[1]&&coord(b[1])>=q[0]&&coord(b[2])<=q[3]&&coord(b[3])>=q[2])hits[count++]=i;
 }
 return count;
}
#include "geometry.h"
