/* Deterministic refinement of AnglrLog's existing orthographic 3D angler.
 * No screenshots, stock photos, remote assets or generated UI. Supersampled
 * ellipsoid surfaces, material lighting and projected shoreline geometry.
 * Run only with scripts/limited-task.sh. Writes a task-local PPM for encoding. */
const fs=require('node:fs');
const mobile=process.argv.includes('--mobile'), SS=2;
const width=mobile?900:1920,height=mobile?760:600,W=width*SS,H=height*SS;
const rgba=Buffer.alloc(W*H*3),depth=new Float32Array(W*H).fill(-1e6);
const clamp=(n,a=0,b=1)=>Math.max(a,Math.min(b,n));
const rgb=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
const mix=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*clamp(t));
let seed=41;const rand=()=>((seed=seed*16807%2147483647)-1)/2147483646;
const noise=(x,y=0)=>{const n=Math.sin(x*127.1+y*311.7)*43758.5453;return n-Math.floor(n)};
const horizon=.49*H,sunx=W*(mobile?.20:.55),suny=H*.30;
for(let y=0;y<H;y++)for(let x=0;x<W;x++){
 const t=x/W,ny=y/H,glow=Math.exp(-Math.pow((x-sunx)/(W*.17),2)-Math.pow((y-suny)/(H*.28),2));
 let c=mix([12,39,64],[89,131,149],ny/.52);c=mix(c,[211,160,125],glow*.35);
 const ridge=(f,a,b)=>H*(b+a*(Math.sin(t*f)+.45*Math.sin(t*f*2.7+1)+.18*Math.cos(t*f*6.1)));
 const far=ridge(10,.045,.27),mid=ridge(17,.031,.36),near=ridge(26,.013,.444);
 if(y>far)c=mix([31,65,89],[71,111,131],clamp((y-far)/H*2)+glow*.3);
 if(y>mid)c=mix([20,51,69],[49,87,99],(y-mid)/H*3);
 if(y>near)c=mix([15,43,54],[33,69,72],noise(x/SS,y/SS)*.22);
 // Sunset disc just above the far ridge, small enough to preserve the deep-blue scene.
 if(Math.hypot((x-sunx)/SS,(y-suny)/SS)<18&&y<far)c=mix([255,225,168],[239,178,105],(y-suny)/SS/36+.5);
 if(y>=horizon){
  const d=(y-horizon)/(H-horizon),rip=Math.sin(y/SS*(1.15-d*.65)+2*Math.sin(x/SS*.014)+Math.sin(x/SS*.065+y/SS*.08));
  c=mix([49,100,124],[10,40,59],d);
  c=c.map((v,i)=>v+(rip*.5+.5)*[9,16,18][i]*(.25+d));
  const path=Math.exp(-Math.pow((x-sunx)/(SS*(10+90*d)),2));
  const sparkle=clamp((Math.sin(y/SS*1.55+Math.sin(x/SS*.18))+Math.sin(x/SS*.052)*.6-.3)*1.2);
  c=mix(c,[213,168,115],path*sparkle*(.55-d*.2));
 }
 const j=(y*W+x)*3,g=(noise(x/SS,y/SS)-.5)*1.2;for(let k=0;k<3;k++)rgba[j+k]=clamp(c[k]+g,0,255);
}
const scale=H*(mobile?.77:.79)/384,ox=W*(mobile?.64:.765),oy=H*(mobile?.88:.88);
const light=[-.58,-.66,.48];
function plot(x,y,z,c){const i=y*W+x;if(z<depth[i])return;depth[i]=z;for(let k=0;k<3;k++)rgba[i*3+k]=clamp(c[k],0,255)}
function solid(X,Y,Z,rx,ry,rz,hex,angle=0,mat='fabric'){
 const cx=ox+X*scale,cy=oy+Y*scale,co=Math.cos(angle),si=Math.sin(angle),bx=scale*Math.hypot(rx*co,ry*si),by=scale*Math.hypot(rx*si,ry*co),base=rgb(hex);
 for(let y=Math.max(0,Math.floor(cy-by));y<Math.min(H,Math.ceil(cy+by));y++)for(let x=Math.max(0,Math.floor(cx-bx));x<Math.min(W,Math.ceil(cx+bx));x++){
  const u=(co*(x-cx)+si*(y-cy))/(rx*scale),v=(-si*(x-cx)+co*(y-cy))/(ry*scale),r=1-u*u-v*v;if(r<0)continue;
  const w=Math.sqrt(r),z=Z+w*rz;if(z<depth[y*W+x])continue;
  let nx=co*u/rx-si*v/ry,ny=si*u/rx+co*v/ry,nz=w/rz;const len=Math.hypot(nx,ny,nz);nx/=len;ny/=len;nz/=len;
  const diffuse=clamp(nx*light[0]+ny*light[1]+nz*light[2]),fill=clamp(nx*.7-ny*.2+nz*.5),rim=Math.pow(1-w,3)*clamp(-nx*.6-ny*.5);
  const spec=Math.pow(clamp(nx*-.32+ny*-.37+nz*.87),mat==='metal'?42:mat==='skin'?24:15)*(mat==='metal'?.38:mat==='skin'?.09:.025);
  const texture=(mat==='rock'?noise(x/SS*.7,y/SS*.7)*.12:mat==='fabric'?noise(x/SS*1.5,y/SS*1.5)*.025:0);
  const lit=.53+diffuse*.51+fill*.07+texture;
  plot(x,y,z,base.map((v,k)=>v*lit+rim*[28,25,20][k]+spec*[255,236,212][k]+(1-diffuse)*[0,3,7][k]));
 }
}
function rod(a,b,r,hex,mat='fabric'){
 // Analytic capsule: continuous normal field, no bead/ring artifacts at joints.
 const ax=ox+a[0]*scale,ay=oy+a[1]*scale,bx=ox+b[0]*scale,by=oy+b[1]*scale;
 const dx=bx-ax,dy=by-ay,l2=dx*dx+dy*dy,rr=r*scale,base=rgb(hex);
 for(let y=Math.max(0,Math.floor(Math.min(ay,by)-rr));y<Math.min(H,Math.ceil(Math.max(ay,by)+rr));y++)for(let x=Math.max(0,Math.floor(Math.min(ax,bx)-rr));x<Math.min(W,Math.ceil(Math.max(ax,bx)+rr));x++){
  const t=l2?clamp(((x-ax)*dx+(y-ay)*dy)/l2):0,nx=(x-ax-dx*t)/rr,ny=(y-ay-dy*t)/rr,v=1-nx*nx-ny*ny;if(v<0)continue;
  const nz=Math.sqrt(v),z=a[2]+(b[2]-a[2])*t+nz*r;if(z<depth[y*W+x])continue;
  const diffuse=clamp(nx*light[0]+ny*light[1]+nz*light[2]),fill=clamp(nx*.7-ny*.2+nz*.5);
  const spec=Math.pow(clamp(nx*-.32+ny*-.37+nz*.87),mat==='metal'?42:20)*(mat==='metal'?.25:.025);
  plot(x,y,z,base.map((v,k)=>v*(.53+diffuse*.51+fill*.07)+spec*[255,236,212][k]+(1-diffuse)*[0,3,7][k]));
 }
}
function curve(points,r,col,mat='fabric'){
 const [a,b,c,d]=points;let old=a;
 for(let i=1;i<=40;i++){const t=i/40,q=1-t,p=a.map((v,k)=>q*q*q*v+3*q*q*t*b[k]+3*q*t*t*c[k]+t*t*t*d[k]);rod(old,p,r,col,mat);old=p;}
}
function ellipse(X,Y,Z,rx,ry,c,r=1){let last;for(let i=0;i<=80;i++){const a=i/80*Math.PI*2,p=[X+Math.cos(a)*rx,Y+Math.sin(a)*ry,Z];if(last)rod(last,p,r,c);last=p;}}
// Shore connected to the lower-right frame; coherent contact, not a floating plinth.
solid(155,62,-85,315,72,17,'#233e48',-.08,'rock');
for(let i=0;i<45;i++){
 const x=-100+rand()*390,y=8+rand()*70,r=10+rand()*31;
 solid(x,y,-50+y*.4,r,r*(.35+rand()*.28),r*.55,['#435661','#607079','#71807d','#445b62','#8b9084'][i%5],rand()*.6-.3,'rock');
}
solid(2,15,-18,79,18,11,'#66777a',-.04,'rock');
// Circular ripples at the line, subtle rather than a decorative target.
for(let i=0;i<4;i++)ellipse(-267,-16-i*2,-200,16+i*16,3+i*2,['#9fb8be','#668f9e','#4b778d','#3a6379'][i],.65);
// Tackle box with rigid rectangular faces and corner trim.
function box(X,Y,Z,w,h,d,col){
 const a=rgb(col),x0=ox+X*scale,y0=oy+Y*scale;
 for(let y=Math.max(0,Math.floor(y0));y<Math.min(H,y0+h*scale);y++)for(let x=Math.max(0,Math.floor(x0));x<Math.min(W,x0+w*scale);x++){
  const edge=Math.min(x-x0,y-y0,x0+w*scale-x,y0+h*scale-y)/scale;
  plot(x,y,Z,mix(a,[148,167,171],clamp(1-edge/2)*.35));
 }
 rod([X,Y,Z+1],[X+w,Y,Z+1],2,'#9bb0b7','metal');
 rod([X,Y+h,Z+1],[X+w,Y+h,Z+1],2,'#354e5d');
}
box(93,-53,-9,70,59,12,'#354e5d');box(89,-58,-5,78,10,10,'#97a8ad');
for(const x of [101,150]){box(x,-51,0,7,16,2,'#b5c3c4');rod([x+2,-45,3],[x+2,-39,3],1,'#3d5360','metal')}
curve([[115,-60,-1],[115,-76,-1],[140,-76,-1],[140,-60,-1]],2.8,'#253e4d');
// Net: fine diamond mesh inside an elliptical rim, behind the box and arm.
rod([130,-37,-15],[160,-149,-15],2,'#879ca2','metal');ellipse(166,-158,-13,22,32,'#c0c9bf',1.8);
for(let j=-24;j<=24;j+=7){
 for(let i=-18;i<18;i+=6){
  for(const sign of [-1,1]){const x=i,y=j,xx=i+6,yy=j+sign*8;if(x*x/484+y*y/1024<.92&&xx*xx/484+yy*yy/1024<.92)rod([166+x,-158+y,-12],[166+xx,-158+yy,-12],.4,'#7c999f')}
 }
}
// Boots and trouser silhouette. Soft seams and cuffs break up the tubular shapes.
const pants='#3c5655',shirt='#245d67',skin='#e9b28a',vest='#d39b4f',trim='#9a6a38';
for(const [hip,knee,foot,z] of [[-15,-26,-28,-10],[15,23,32,8]]){
 rod([hip,-154,z],[knee,-87,z],16,pants);rod([knee,-88,z],[foot,-23,z],12.5,pants);
 rod([hip-8,-145,z+13],[knee-8,-90,z+13],.7,'#687e73');

 solid(foot,-27,z+3,14,23,14,'#243c43');solid(foot-7,-8,z+5,23,10,16,'#243943');
 solid(foot-7,-2,z+6,24,4,16,'#162d36');
 solid(foot,-44,z+6,15,5,14,'#84958b');
 for(let l=0;l<3;l++)rod([foot-12,-25+l*5,z+18],[foot+4,-24+l*5,z+18],.75,'#677d81');
}
solid(2,-157,1,33,22,24,pants);
// Far sleeve and hand, then tailored torso/vest.
rod([-16,-232,-22],[-54,-217,-16],12,shirt);rod([-54,-217,-16],[-76,-225,5],10,shirt);
solid(-77,-225,12,10,8,7,skin,0,'skin');
solid(0,-210,0,37,53,25,shirt,-.07);solid(0,-213,6,34,44,24,vest,-.07);
rod([-22,-244,28],[-23,-224,30],3,'#e7b96c');rod([21,-242,27],[23,-224,29],3,'#ba8244');
rod([-2,-248,32],[-2,-174,32],1.4,'#614d3c','metal');
for(let i=0;i<15;i++)rod([-3,-242+i*4.2,34],[-.5,-242+i*4.2,34],.45,'#e1c18b','metal');
for(const x of [-20,17]){
 solid(x,-204,29,12,16,4,trim,-.04);solid(x,-207,33,12,9,3,'#e0ab5b',-.04);
 rod([x-8,-216,35],[x+8,-216,35],.65,'#f1c87c');solid(x,-205,36,1.6,1.6,1,'#b1a180',0,'metal');
}
rod([-21,-174,21],[23,-174,23],2.3,'#34494a');box(0,-178,35,9,7,2,'#667b78');
// Neck, hair and face: unified soft facial planes, recessed eyes, small nose.
solid(0,-264,1,12,16,12,skin,0,'skin');solid(0,-260,8,20,8,16,'#173f49');
solid(0,-297,1,32,36,28,'#343431',-.04);solid(-6,-295,8,29,34,27,skin,-.07,'skin');
solid(-10,-279,19,22,18,18,'#e4a47e',-.05,'skin');
solid(-20,-294,32,13,16,8,'#edb68d',-.05,'skin');
solid(-29,-296,23,7,6,6,'#edb48b',-.3,'skin');
solid(17,-295,29,8,11,5,skin,.1,'skin');solid(18,-295,34,3.3,5.2,1.5,'#cb8e6e',.1,'skin');
solid(17,-311,19,12,9,11,'#3b3933');
for(const [x,y,z,rx] of [[-16,-302,36,5.3],[-31,-302,27,3.1]]){
 solid(x,y,z,rx,5,2.2,'#725d4b',0,'skin');solid(x-.3,y-.1,z+2,rx*.82,3.8,1.9,'#f6e9d1');
 solid(x-1,y,z+4,rx*.42,3.1,1.2,'#283e3f');solid(x-1.7,y-1.2,z+5,1.05,1.05,.7,'#fff4dc');
 rod([x-rx,-310,z],[x+rx,-309,z],1.25,'#584334');
}
curve([[-23,-280,35],[-19,-277,38],[-12,-277,39],[-9,-281,38]],.9,'#a26954');
solid(-7,-289,37,5.8,3.5,1,'#e5a083',0,'skin');
// Cap crown, bill, stitched panels and a small fabric badge.
solid(0,-323,1,35,23,30,'#dda94f',-.04);solid(0,-313,11,36,6,28,'#9d733e',-.04);
solid(-22,-315,25,32,4.5,17,'#e2b45b',-.09);
curve([[-24,-330,22],[-18,-343,23],[-8,-346,20],[2,-346,3]],.7,'#efc36f');
curve([[14,-338,24],[17,-330,30],[20,-321,29],[20,-316,26]],.7,'#be8d41');
solid(0,-347,2,3,2,3,'#bd8e43');box(-14,-335,28,11,8,1,'#c08c42');
// Near sleeve, crease and cuff; curled fingers rather than a single mitten.
rod([27,-231,15],[18,-207,38],13,shirt);rod([18,-207,38],[-34,-220,43],10.5,shirt);
rod([7,-207,50],[-21,-214,53],.7,'#4f8790');solid(-34,-220,45,8,11,8,'#194954',-.3);
rod([-66,-229,39],[-19,-211,48],3.3,'#cca66b');
solid(-45,-221,48,10.5,7.5,6.5,skin,-.25,'skin');
for(let i=0;i<4;i++)solid(-51+i*4,-222+i*.6,53,2.6,5.3,2.8,'#e6aa81',-.32,'skin');
solid(-43,-227,52,6.6,3.5,3.7,'#f0bc92',-.5,'skin');
solid(-27,-205,45,7,8,5,'#173b46');solid(-27,-205,50,4.8,5.6,2.3,'#9cabb0',0,'metal');ellipse(-27,-205,54,2.4,3.2,'#344e59',.6);
const tip=[-265,-290,43];curve([[-64,-229,43],[-120,-268,43],[-194,-291,43],tip],1.2,'#283f4c','metal');
for(let i=1;i<=4;i++){const t=i/5;solid(-65-200*t,-229-81*t+20*t*t,45,2.2,1.2,1,'#99aeb4',0,'metal')}
curve([tip,[-269,-224,41],[-266,-112,41],[-267,-18,40]],.35,'#adbec1');
// Reed clumps grow from the same shore plane as the character and equipment.
for(let i=0;i<24;i++){
 const x=168+rand()*100,y=30+rand()*35;
 curve([[x,y,45],[x-8,y-16,45],[x-10+rand()*20,y-28,45],[x-18+rand()*32,y-36-rand()*25,45]],.75,['#6a8370','#8e9b78','#526d65'][i%3]);
}
// Simple lantern resting on rock: warm highlight is localized to the object.
box(185,-31,35,17,28,4,'#364b4c');box(189,-27,37,9,19,2,'#e4b366');
curve([[185,-31,40],[181,-49,40],[205,-49,40],[202,-31,40]],1.2,'#91a09b','metal');
solid(194,-32,41,12,3,5,'#40534f');solid(194,-2,41,12,3,5,'#344746');
// Box-filter supersampling; the JPEG/WebP encoder never sees jagged procedural edges.
const out=Buffer.alloc(width*height*3);
for(let y=0;y<height;y++)for(let x=0;x<width;x++)for(let k=0;k<3;k++){
 let sum=0;for(let yy=0;yy<SS;yy++)for(let xx=0;xx<SS;xx++)sum+=rgba[((y*SS+yy)*W+x*SS+xx)*3+k];out[(y*width+x)*3+k]=Math.round(sum/(SS*SS));
}
const target='.weather-detail-20261204/shore-refined-'+(mobile?'mobile':'wide')+'.ppm';
fs.writeFileSync(target,Buffer.concat([Buffer.from(`P6\n${width} ${height}\n255\n`),out]));console.log(target,width,height);
