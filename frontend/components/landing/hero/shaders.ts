/**
 * The pencil look, in two passes. The first writes, for every pixel, which part is there, which
 * way it faces, how far away and how bright it is. The second redraws that as a drawing: lines
 * where parts meet or bend, hatching and smudged graphite in the shade, white chalk in the light,
 * all broken up by paper grain. `reveal` grows outward from our gear, so scenes are drawn in.
 */

/** Smooth noise, shared by both passes so they agree on where the drawing has reached. */
const NOISE = `
float h(vec2 p){
  vec3 q=fract(vec3(p.xyx)*.1031);
  q+=dot(q,q.yzx+33.33);
  return fract((q.x+q.y)*q.z);
}
float n(vec2 p){
  vec2 i=floor(p),f=fract(p);
  f=f*f*(3.-2.*f);
  return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);
}
// how far the drawing has reached: outward from the gear, or (the car) inward to it
float outward(float k,float rad,float nz){
  return k*2.1-rad-nz;
}
float inward(float k,float rad,float nz){
  return k*2.6-1.9+rad-nz;
}
`;

export const PARTS_VERTEX = `#version 300 es
layout(location=0) in vec3 p;
layout(location=1) in vec3 n;
uniform mat4 M,V,Q;
out vec3 vn;
out float vz;
out vec3 vp;
flat out vec3 up;
void main(){
  vec4 w=V*(M*vec4(p,1.));
  up=V[1].xyz;
  vn=mat3(V)*normalize(mat3(M)*n);
  vz=-w.z;
  vp=w.xyz;
  gl_Position=Q*w;
}`;

export const PARTS_FRAGMENT = `#version 300 es
precision highp float;
in vec3 vn;
in float vz;
in vec3 vp;
flat in vec3 up;
uniform float id,red,dark,gloss,reveal,carReveal,unit,px;
uniform vec2 centre,res;
layout(location=0) out vec4 a;
layout(location=1) out vec4 b;
${NOISE}
// a part that is not sketched yet must not hide the gear behind it
void main(){
  vec2 fp=gl_FragCoord.xy,fq=fp/px;
  if(id>39.5){
    float rad=length((fp-centre)/res.y),nz=n(fq/19.+3.)*.22+n(fq/60.)*.12;
    if((id>169.5?inward(carReveal,rad,nz):outward(reveal,rad,nz))<.012)discard;
  }
  vec3 nn=normalize(vn),v=normalize(-vp);
  if(dot(nn,v)<0.)nn=-nn;
  vec3 l=normalize(vec3(-.55,.75,.5));
  float d=dot(nn,l)*.5+.5,s=pow(max(dot(reflect(-l,nn),v),0.),14.);
  float z=clamp((vz-20.)/(1400.*unit),0.,1.)*255.;
  a=vec4(nn*.5+.5,id/255.);
  float lit=clamp(d*.78+s*.45,0.,1.)*(1.-dark);
  if(gloss>0.){
    // what polished paint mirrors: a bright sky low down, cut off sharply by a dark horizon
    vec3 r=reflect(-v,nn);
    float y=dot(r,up),top=dot(nn,up);
    float sky=smoothstep(.015,.05,y)*(1.-smoothstep(.12,.34,y));
    float land=smoothstep(-.62,-.04,y)*(1.-smoothstep(-.01,.03,y));
    float lamp=smoothstep(.93,.95,dot(r,normalize(up*.86+vec3(-.45,0.,.25))));
    float m=.5+.24*top-.34*land-.16*smoothstep(-.1,-.9,top);
    m=mix(m,1.,max(sky*.92,lamp*.85));
    lit=mix(lit,clamp(m,0.,1.)*(1.-dark),gloss);
  }
  b=vec4(floor(z)/255.,fract(z),lit,red);
}`;

export const DRAWING_VERTEX = `#version 300 es
void main(){
  vec2 p=vec2(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.);
  gl_Position=vec4(p,0.,1.);
}`;

export const DRAWING_FRAGMENT = `#version 300 es
precision highp float;
uniform sampler2D A,B;
uniform vec2 res,centre;
uniform float px,seed,reveal,shade,carReveal,carShade,unit,gearReveal,gearShade,fade,distanceTo,chalk,neat;
out vec4 o;
${NOISE}
vec4 sA(vec2 p){
  return texelFetch(A,ivec2(clamp(p,vec2(0),res-1.)),0);
}
vec4 sB(vec2 p){
  return texelFetch(B,ivec2(clamp(p,vec2(0),res-1.)),0);
}
float dz(vec4 b){
  return (b.x*255.+b.y)/255.*1400.;
}
vec2 wob(vec2 p,float s,float k){
  vec2 q=p/px;
  return p+px*k*(vec2(n(q/27.+s),n(q/27.+s+71.))-.5+.45*(vec2(n(q/8.+s*2.),n(q/8.+s*2.+31.))-.5));
}
// how much of the gear, the things around it and the car is drawn at this pixel
vec3 lines,tones;
float drawn(float a,vec3 by){
  float id=a*255.;
  return id<39.5?by.x:id<169.5?by.y:by.z;
}
// strongest crease or silhouette through p. y: how far its parts are drawn, z: redness
vec3 edge(vec2 p,float w){
  vec4 a0=sA(p),b0=sB(p);
  float d0=dz(b0),e=0.,gr=a0.a>0.?drawn(a0.a,lines):0.,rd=b0.a;
  for(int i=0;i<4;i++){
    float t=float(i)*.7854;
    vec2 q=vec2(cos(t),sin(t))*w;
    vec4 a1=sA(p+q),a2=sA(p-q),b1=sB(p+q),b2=sB(p-q);
    float k=abs(a1.a-a2.a)>.002?1.:0.;
    if(a1.a>0.&&a2.a>0.){
      k=max(k,smoothstep(.12,.45,1.-dot(a1.xyz*2.-1.,a2.xyz*2.-1.)));
      k=max(k,smoothstep(2.,5.,abs(dz(b1)+dz(b2)-2.*d0)*max(.2,a0.z*2.-1.)));
    }
    if(k>e){
      e=k;
      gr=min(a1.a>0.?drawn(a1.a,lines):1.,a2.a>0.?drawn(a2.a,lines):1.);
    }
    if(k>.5){
      rd=max(rd,max(b1.a*step(.001,a1.a),b2.a*step(.001,a2.a)));
    }
  }
  return vec3(e,gr,rd);
}
float hatch(vec2 p,float an,float per,float dark,float s){
  vec2 q=mat2(cos(an),-sin(an),sin(an),cos(an))*p/px;
  q.y+=2.2*(n(q/vec2(46.,30.)+s)-.5);
  float r=floor(q.y/per),f=abs(fract(q.y/per)-.5)*2.;
  float br=smoothstep(.12,.42,n(vec2(q.x/34.+r*9.7,r*3.1+s))+dark*.45-.1);
  return (1.-smoothstep(.18+dark*.42,.5+dark*.42,f))*br*(.6+.4*h(vec2(r,s)));
}
void main(){
  vec2 p=gl_FragCoord.xy,q=p/px;
  float g=n(q/.95)*.55+n(q/2.3+9.)*.45;
  vec2 pw=wob(p,seed,1.6);
  vec4 a=sA(pw),b=sB(pw);
  bool on=a.a>0.;
  float id=a.a*255.,gear=on&&id<39.5?1.:0.;
  float rad=length((p-centre)/res.y),nz=n(q/19.+3.)*.22+n(q/60.)*.12;
  lines=smoothstep(0.,.16,vec3(outward(gearReveal,rad,nz),outward(reveal,rad,nz),inward(carReveal,rad,nz)));
  tones=smoothstep(0.,.16,vec3(outward(gearShade,rad,nz),outward(shade,rad,nz),inward(carShade,rad,nz)));
  vec3 e1=edge(wob(p,seed*(1.-neat)+5.,mix(2.2,.7,neat)),mix(1.05,.62,neat)*px),e2=edge(wob(p,seed+40.,mix(4.2,1.4,neat)),.7*px);
  vec2 bd=min(p,res-p)/px;
  float vig=smoothstep(4.,70.,bd.x+nz*90.-20.)*smoothstep(2.,34.,bd.y+nz*60.-12.);
  float far=on?clamp((dz(b)-distanceTo-40.)/420.,0.,1.):0.;
  float pr=mix(.55+.6*n(q/38.+seed*.3),.95,neat*.8);
  float ln=max(e1.x*pr*e1.y,e2.x*.5*(1.-neat*.8)*n(q/50.+seed)*1.6*e2.y)*mix(1.,.35,far);
  float tone=0.,wh=0.,body=0.;
  if(on){
    float ao=0.,d0=dz(b);
    // darker in corners: is this pixel behind the middle of its neighbours on either side?
    for(int i=0;i<7;i++){
      float t=float(i)*2.4,r=(2.5+float(i)*2.2)*px;
      vec2 s=vec2(cos(t),sin(t))*r;
      if(sA(pw+s).a>0.&&sA(pw-s).a>0.){
        float dd=d0-.5*(dz(sB(pw+s))+dz(sB(pw-s)));
        ao+=1.7*smoothstep(.3,2.2,dd)*(1.-smoothstep(9.,26.,dd));
      }
    }
    float sh=b.z-ao*.055,dk=clamp(mix(.98,1.06,gear)-sh*1.2,0.,1.),rv=drawn(a.a,tones);
    float an=.72+(h(vec2(floor(id+.5),3.))-.5)*.9;
    float t1=hatch(p,an,3.6,dk,floor(id)+seed*.0)*smoothstep(.12,.4,dk),t2=hatch(p,an+1.05,3.9,dk,floor(id)+9.)*smoothstep(.5,.78,dk);
    tone=(dk*dk*.42+t1*.5*(.35+dk)+t2*.45)*rv*mix(1.,.42,far);
    wh=smoothstep(.8,1.,sh)*hatch(p,an+.2,3.2,.9,4.)*rv*(1.-far);
    body=drawn(a.a,lines);
  }
  float rl=mix(on?b.a:0.,e1.z,step(.3,e1.x));
  vec3 ink=vec3(.085,.075,.1),rd=vec3(.80,.09,.09),cl=mix(mix(ink,vec3(.42,.03,.05),rl),vec3(1.,.965,.955),chalk),ct=mix(ink,rd,on?b.a:0.);
  float bite=smoothstep(.0,.62,g);
  float al=clamp(ln*1.15,0.,1.);
  al=clamp(al*mix(.45,1.15,smoothstep(.75-al*.8,1.05-al*.6,g+.25)),0.,.95);
  float at=clamp(tone*mix(.35,1.35,bite)+(on?b.a*.2*mix(.4,1.2,bite)*drawn(a.a,tones):0.),0.,.9);
  // the car's paint: the brand red (accent, #dc2626), a little deeper in the shade but the same
  // red, with clean highlights. The pencil grain lets about a tenth of the pink ground through,
  // so the paint is mixed a little stronger than #dc2626 to show as #dc2626.
  float paint=on&&id>169.5?b.a:0.;
  if(paint>.01){
    float lightness=b.z;
    vec3 brand=vec3(.86,.07,.07);
    vec3 coat=mix(brand*.68,brand,smoothstep(.06,.46,lightness));
    coat=mix(coat,vec3(1.,.93,.92),smoothstep(.74,.86,lightness)*.95);
    ct=mix(ct,coat,paint);
    float grainy=mix(.80,1.,smoothstep(.1,.5,g))*mix(1.,.93+.07*step(.5,hatch(p,.72,3.4,.5,2.)),1.);
    at=mix(at,.97*grainy*drawn(a.a,tones),paint);
  }
  float aw=clamp(body*.24*(1.-chalk*.75)+wh*.8*mix(.4,1.2,bite),0.,.95)*(on?1.:0.);
  vec4 c=vec4(vec3(1.,.975,.97)*aw,aw);
  c=vec4(ct*at,at)+c*(1.-at);
  c=vec4(cl*al,al)+c*(1.-al);
  o=c*vig*fade;
}`;
