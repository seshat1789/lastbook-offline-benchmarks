/* Decode the eqprtwnlLFCSMUG predictor set. The stored deltas stay signed
 * 32-bit. Predictors use binary64 and round ties toward positive infinity. */
typedef struct {I x,y,w,h,fx,fy,fw,fh,q;} Bounds;
typedef struct {I *x,*y,*hx,*hy,*skip;int used,limit;} Work;
static I rnd(double v){
 double f=floor(v);
 if(f>=-2147483648.0&&f<2147483647.0)return (I)f+(v-f>=.5);
 return (I)(int64_t)(fmod(f+(v-f>=.5),4294967296.0));
}
static int phase(double x){return min(7,max(0,(int)floor((x+.5)*8)));}
static int bounds(const U8 *ix,int len,int i,Bounds *b){
 U words[4];OK(box(ix,len,i,words)>0);
 double x=coord(words[0])*1e6,y=coord(words[2])*1e6;
 double r=coord(words[1])*1e6,t=coord(words[3])*1e6;
 OK(fabs(x)<=181e6&&fabs(y)<=91e6&&fabs(r)<=181e6&&fabs(t)<=91e6);
 b->x=rnd(x);b->y=rnd(y);b->w=rnd(r)-b->x;b->h=rnd(t)-b->y;
 int dx=b->x<8000000?0:b->x<12000000?8:16,dy=b->y<51000000?24:32;
 b->fx=dx+phase(x-b->x);b->fy=dy+phase(y-b->y);
 b->fw=dx+phase(rnd(r)-r);b->fh=dy+phase(rnd(t)-t);
 b->q=430-rnd(17*(b->y/1e6-49));
 return 1;
}
static int bucket(I x){return x<24?0:x<96?1:x<384?2:3;}
static int width(I w){return w<48?0:w<128?1:w<300?2:w<900?3:4;}
static int bounded(int k){return max(0,min(7,k));}
static void restore(I *x,int n,U key,I span){
 int cut=1+(key>>1),neg=key&1;
 I sum=0,a=0,b=neg?2147483647:-2147483647;
 for(int i=1;i<n;i++){
  if(i!=cut)sum+=x[i];
  if(i<cut)a=neg?max(a,sum):min(a,sum);
  else b=neg?min(b,sum):max(b,sum);
 }
 x[cut]=a-b+(neg?-span:span);
}
static void rectangle(Stream *s,const Bounds *b,I *x,I *y,I ox,I oy){
 I w=b->w-ox-signval(s,320+b->fw);
 I h=b->h-oy-signval(s,320+b->fh);
 double q=b->q;
 int wide=(double)w*w*q>(double)h*h*1000;
 I a=wide?w:h,c=wide?h:w;
 U signs=take(s,183);
 I value=take(s,179+bucket(c));
 double d=(double)a*a-4.0*value*((double)c-value)*(wide?1000/q:q/1000);
 I root=rnd((a-sqrt(d>0?d:0))*.5);
 I m=root+signval(s,184+bucket(a)),primary=signs&16?a-m:m;
 I dx=wide?primary:value,dy=wide?value:primary;
 x[1]=signs&8?-dx:dx;y[1]=signs&4?-dy:dy;
 x[2]=signs&2?dx-w:w-dx;y[2]=signs&1?dy-h:h-dy;
}
static void final_edge(Stream *s,I *x,I *y,int count,int q){
 double a=x[1],b=y[1],dx=0,dy=0;
 for(int j=1;j<count-1;j++){dx-=x[j];dy-=y[j];}
 double norm=q*a*a+1000*b*b;
 double factor=norm?(q*dx*a+1000*dy*b)/norm:0;
 int j=count-1,c=190+(count>10?2:0);
 x[j]=rnd(a*factor)+signval(s,c);
 y[j]=rnd(b*factor)+signval(s,c+1);
}
static void predict(Stream *s,I *x,I *y,int i,int f,int ix,int iy,int q){
 double a=x[i-1],b=y[i-1],last=fabs(a)+fabs(b);
 int key=0,glide=0;
 if(i>=3&&i-2!=ix&&i-2!=iy){
  double c=x[i-2],d=y[i-2],unit=fmax(1,fabs(c)+fabs(d)),size=fmax(1,last);
  double cross=fabs(c*b-d*a),dot=a*c+b*d,turn=cross/(unit*size);
  glide=f&&4*cross<dot;
  key=(unit>size*3||size>unit*3)?5:dot<0?4:turn<.02?1:turn<.11?2:3;
  if(glide)key+=6;
 }
 if(!f){double temp=a;a=-b*1000;b=temp*q;}
 int swap=fabs(b)>fabs(a);
 I *u=swap?y:x,*v=swap?x:y;
 double r=swap?b:a,t=swap?a:b,extra=0;
 int ctx=472+key*8;
 I delta=glide?(I)r:0;
 u[i]=delta+signval(s,ctx+bounded(scale((U)(uint64_t)last)-3));
 if(glide&&r&&u[i-2]&&fabs(r-u[i-2])<.25*fabs(r)){
  double shift=t-(double)u[i-1]*v[i-2]/u[i-2];
  extra=.75*shift*u[i]/r;
 }
 I pred=r?rnd(t*u[i]/r+extra):0;
 U dist=(U)(uint64_t)fabs((double)u[i]-delta);
 v[i]=pred+signval(s,ctx+96+bounded(scale(dist)-2));
}
static int path(Stream *s,Work *w,const Bounds *b,int f,int n,int closed){
 if(!n)return 1;
 int count=n-closed;
 OK(count>=1&&w->used+n-1<=w->limit);
 I *x=w->x,*y=w->y;
 I ox=signval(s,f==4?84:280+b->fx);
 I oy=signval(s,f==4?85:280+b->fy);
 int quad=closed&&n==5,gap=f&&f!=4&&count>2&&!quad&&count<=24;
 int ix=-1,iy=-1;
 I wx=0,wy=0;
 U kx=0,ky=0;
 if(gap){
  int u=count<=5?0:count<=10?1:count<=20?2:3;
  kx=take(s,94+u);ky=take(s,98+u);
  wx=b->w-ox-signval(s,360+b->fw);
  wy=b->h-oy-signval(s,360+b->fh);
  ix=1+(kx>>1);iy=1+(ky>>1);
  OK(ix>=1&&ix<count&&iy>=1&&iy<count);
 }
 U runs=count>=4?take(s,count<=8?174:175):0;
 OK(runs<=(U)count);
 if(runs){
  memset(w->skip,0,count*sizeof(I));
  U at=1;
  for(U j=0;j<runs;j++){
   U pos=take(s,176),len=take(s,177),loc=take(s,178);
   OK(pos<(U)count&&len<(U)count);
   pos+=at;len+=quad?3:2;
   OK(pos+len<=(U)count);
   int step=loc&1?-1:1,idx=w->used-(loc>>1);
   w->skip[pos]=len;
   for(U k=0;k<len;k++,idx+=step){
    OK(idx>0&&idx<w->used);
    x[pos+k]=step*w->hx[idx];y[pos+k]=step*w->hy[idx];
   }
   at=pos+len;
  }
 }
 int coupled=quad&&!f&&!runs;
 if(coupled)rectangle(s,b,x,y,ox,oy);
 for(int i=coupled?3:1;i<count;i++){
  if(runs&&w->skip[i]){i+=w->skip[i]-1;continue;}
  if(f!=4&&((quad&&i==2)||(count==2&&i==1))){
   I dx=b->w-ox-(quad?abs(x[1]):0),dy=b->h-oy-(quad?abs(y[1]):0);
   U a=take(s,quad?88:400+b->fw),c=take(s,quad?89:400+b->fh);
   x[i]=(dx-unpack(a>>1))*(a&1?-1:1);
   y[i]=(dy-unpack(c>>1))*(c&1?-1:1);
  }else if(quad&&i==3){
   x[i]=signval(s,104)-x[1];y[i]=signval(s,105)-y[1];
  }else if(!f&&closed&&count>=6&&!(count&1)&&i==count-1){
   final_edge(s,x,y,count,b->q);
  }else if(i==ix||i==iy){
   if(i!=ix)x[i]=signval(s,106);
   if(i!=iy)y[i]=signval(s,107);
  }else if(i==1||i-1==ix||i-1==iy){
   x[i]=signval(s,f!=4?240+5*f+width(b->w):112);
   y[i]=signval(s,f!=4?260+5*f+width(b->h):129+bucket(abs(x[i])));
  }else predict(s,x,y,i,f,ix,iy,b->q);
 }
 if(gap){restore(x,count,kx,wx);restore(y,count,ky,wy);}
 I ax=0,ay=0,lx=0,ly=0;
 for(int i=1;i<count;i++){ax+=x[i];ay+=y[i];lx=min(ax,lx);ly=min(ay,ly);}
 if(closed){x[count]=-ax;y[count]=-ay;}
 x[0]=ox-lx+b->x;y[0]=oy-ly+b->y;
 for(int i=1;i<n;i++){w->hx[w->used]=x[i];w->hy[w->used++]=y[i];}
 return 1;
}
static int letter(int x){
 return x>=65&&x<=90?x-64:x>=97&&x<=122?x-96:x==32?27:x>=48&&x<=57?28:x>=128?29:30;
}
#define SPACE(bytes) do{if((bytes)>cap-at)return -10000;}while(0)
static int body(Stream *s,Work *work,const U8 *ix,int len,int n,const U8 *groups,U ng,U8 *out,U cap){
 U keys[128]={0},previous[128],names[128],sizes[128];
 U at=4*(n+1);OK(at<=cap);
 for(int i=0;i<n;i++){
  Bounds b;OK(bounds(ix,len,i,&b)>0);
  U id=load(ix+42+14*i),key=(id>>3)+1,k=(id>>3)&127;
  int ctx=1+min(31,ix[40+14*i]);
  U style;
  if(keys[k]==key){U v=take(s,439+ctx);style=v?v-1:previous[k];}
  else style=take(s,ctx);
  OK(style<ng);
  keys[k]=key;previous[k]=style;
  int f=groups[style];OK(f<4);
  SPACE(12);put(out+4*i,at);
  U8 *record=out+at;put(record,id);shortput(record+4,style);at+=12;
  U tag=take(s,33+f);
  names[i]=at;
  if(tag>=128){
   U tail=symbol(s,37);OK(tail<sizeof(endings)/sizeof(*endings));
   U suffix=(U)strlen(endings[tail]),size=tag-128;
   OK(size<65535&&size>=suffix);SPACE(size);
   int q=0;
   for(U j=0;j<size-suffix;j++){int ch=symbol(s,38+q);out[at++]=ch;q=letter(ch);}
   memcpy(out+at,endings[tail],suffix);at+=suffix;
  }else if(tag){
   OK(tag<=(U)i);
   U size=sizes[i-tag];SPACE(size);memcpy(out+at,out+names[i-tag],size);at+=size;
  }
  sizes[i]=at-names[i];shortput(record+6,tag?sizes[i]:65535);
  U start=at,t=take(s,208+8*f+bounded(scale(max(1,max(b.w,b.h)))-4));
  U parts=t?1:take(s,75);
  OK(parts<=(U)work->limit);SPACE(4);put(out+at,parts);at+=4;
  for(U j=0;j<parts;j++){
   U kind=(t?t:take(s,74))-1,m=kind>>1;
   OK(m<(U)work->limit);SPACE(4+m*8);
   int ret=path(s,work,&b,t?f:4,m,kind&1);
   if(ret<0)return ret;
   put(out+at,m);at+=4;
   for(U a=0;a<m;a++){put(out+at,work->x[a]);put(out+at+4,work->y[a]);at+=8;}
  }
  put(record+8,at-start);
 }
 put(out+4*n,at);OK(finish(s));return (int)at;
}
API int geo_page(const Model *m,const U8 *ix,int len,int n,const U8 *src,int bytes,const U8 *groups,int ng,U8 *out,U cap){
 OK(m&&bytes>=4&&n>0&&n<=128&&len>=32+14*n&&ng>0&&ng<=65536);
 Stream r={src+4,src+bytes,m->t+172,load(src),13,664,0};
 U size=take(&r,0);OK(size>=16+8*(U)n&&size<=4*1024*1024);
 /* Each coordinate pair consumes at least two bytes in the original stream. */
 U limit=1+size/2;
 I *p=calloc(5*limit,sizeof(I));OK(p);
 Work w={p,p+limit,p+2*limit,p+3*limit,p+4*limit,1,(int)limit};
 int result=body(&r,&w,ix,len,n,groups,ng,out,cap);
 free(p);return result;
}
