const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const Live=require('../javascript/sachi-live.js'),atlas=require('../images/sachi-live/atlas.js');

const STACK=['back','lockL','neck','face','wisp','lockR','top','body'];
const MAX={hair:1.5,face:1.5,shirt:1.5,wind:1.5};
const [ART_W,ART_H]=atlas.artBounds.slice(2),S=Live.STRIDE;
const meshes=Live.buildMeshes(atlas);
const mesh=name=>meshes.find(item=>item.name===name);
const restX=(m,i)=>m.rig[i*S],restY=(m,i)=>m.rig[i*S+1];
const pose=(time,settings,rest=false)=>{const state=Live.sample(time,settings,rest);return meshes.map(m=>Float32Array.from(Live.deform(m,state)));};
const apart=(a,b)=>{let d=0;a.forEach((p,m)=>{for(let i=0;i<p.length;i++)d=Math.max(d,Math.abs(p[i]-b[m][i]));});return d;};
const fromRest=positions=>{let d=0;positions.forEach((p,m)=>{for(let i=0;i<meshes[m].count;i++)d=Math.max(d,Math.hypot(p[i*2]-restX(meshes[m],i),p[i*2+1]-restY(meshes[m],i)));});return d;};

test('the atlas holds the eight layers in paint order, inside the artwork and the texture',()=>{
  assert.deepEqual(atlas.layers.map(layer=>layer.name),STACK);
  assert.deepEqual(atlas.artBounds,[130,81,708,970]);
  const sprites=[];
  for(const layer of atlas.layers){
    const [x0,y0,x1,y1]=layer.box;
    assert.ok(0<=x0&&x0<x1&&x1<=ART_W&&0<=y0&&y0<y1&&y1<=ART_H,layer.name+' lies inside the artwork');
    sprites.push([layer.name,layer.at[0],layer.at[1],x1-x0,y1-y0]);
    // Every mesh cell touches the layer's rectangle.
    layer.cells.runs.forEach((runs,index)=>{
      const row=layer.cells.row+index;
      assert.ok(row*atlas.cell<y1&&(row+1)*atlas.cell>y0,layer.name+' row '+row);
      assert.equal(runs.length%2,0);
      for(let i=0;i<runs.length;i+=2)assert.ok(runs[i]<runs[i+1]&&runs[i]*atlas.cell<x1&&runs[i+1]*atlas.cell>x0,layer.name+' run in row '+row);
    });
  }
  const face=atlas.layers.find(layer=>layer.name==='face').box;
  assert.equal(atlas.eyes.left.frames.length,atlas.eyes.right.frames.length);
  assert.ok(atlas.eyes.left.frames.length>=4,'enough in-between frames for a smooth blink');
  for(const side of ['left','right']){
    const [x0,y0,x1,y1]=atlas.eyes[side].box;
    assert.ok(face[0]<=x0&&x1<=face[2]&&face[1]<=y0&&y1<=face[3],side+' eye lies on the face');
    atlas.eyes[side].frames.forEach((at,index)=>sprites.push([side+' eye '+index,at[0],at[1],x1-x0,y1-y0]));
  }
  for(const [name,x,y,w,h] of sprites)assert.ok(x>=0&&y>=0&&x+w<=atlas.size[0]&&y+h<=atlas.size[1],name+' fits the texture');
  for(let a=0;a<sprites.length;a++)for(let b=a+1;b<sprites.length;b++){
    const [na,ax,ay,aw,ah]=sprites[a],[nb,bx,by,bw,bh]=sprites[b];
    assert.ok(ax+aw<=bx||bx+bw<=ax||ay+ah<=by||by+bh<=ay,na+' and '+nb+' do not share texture space');
  }
  const header=fs.readFileSync(path.join(__dirname,'..',atlas.image)).subarray(0,24);
  assert.equal(header.subarray(1,4).toString(),'PNG');
  assert.deepEqual([header.readUInt32BE(16),header.readUInt32BE(20)],atlas.size);
});

test('each layer gets a mesh the renderers can index, with the eyes riding on the face',()=>{
  assert.deepEqual(meshes.map(m=>m.name),['back','lockL','neck','face','eye-left','eye-right','wisp','lockR','top','body']);
  for(const m of meshes){
    assert.ok(m.count>0&&m.count<65536,m.name+' fits 16-bit indices');
    assert.equal(m.triangles.length%3,0);assert.equal(m.quads.length/4*6,m.triangles.length);
    assert.ok(m.triangles.every(index=>index<m.count));
    for(let q=0;q<m.triangles.length;q+=3){
      const [a,b,c]=[m.triangles[q],m.triangles[q+1],m.triangles[q+2]];
      const area=(restX(m,b)-restX(m,a))*(restY(m,c)-restY(m,a))-(restX(m,c)-restX(m,a))*(restY(m,b)-restY(m,a));
      assert.ok(area>=0,m.name+' triangles all face the same way at rest');
    }
  }
  // An eye vertex and the face vertex at the same place move as one.
  const face=mesh('face'),state=Live.sample(3.3,MAX),moved=Float32Array.from(Live.deform(face,state));
  for(const side of ['eye-left','eye-right']){
    const eye=mesh(side),positions=Live.deform(eye,state);let shared=0;
    for(let i=0;i<eye.count;i++)for(let j=0;j<face.count;j++)if(restX(eye,i)===restX(face,j)&&restY(eye,i)===restY(face,j)){
      shared++;assert.ok(Math.hypot(positions[i*2]-moved[j*2],positions[i*2+1]-moved[j*2+1])<1e-4);
    }
    assert.ok(shared>20,side+' shares vertices with the face');
  }
});

test('settings are clamped and unusable values are ignored',()=>{
  assert.deepEqual(Live.options({hair:9,face:NaN,shirt:-1,wind:'2',speed:0,fps:500}),{hair:1.5,face:1,shirt:0,wind:1,speed:.1,fps:120});
  assert.deepEqual(Live.options({speed:5,fps:0}),{...Live.DEFAULTS,speed:2,fps:1});
  assert.deepEqual(Live.options(),Live.DEFAULTS);
});

test('the loop closes exactly and its seam is an ordinary step',()=>{
  for(const time of [0,3.3,11.85,19.99])assert.ok(apart(pose(time,MAX),pose(time+Live.DURATION,MAX))<1e-3,'t = '+time);
  assert.ok(apart(pose(-1,MAX),pose(19,MAX))<1e-3);
  let largest=0;
  for(let k=0;k<200;k++)largest=Math.max(largest,apart(pose(k*.1,{}),pose(k*.1+.01,{})));
  const seam=apart(pose(19.995,{}),pose(.005,{}));
  assert.ok(seam<.1&&seam<largest,'seam step '+seam.toFixed(4)+' px, largest step elsewhere '+largest.toFixed(4)+' px');
});

test('the loop begins at the artwork, and no movement means the artwork itself',()=>{
  assert.equal(fromRest(pose(7,MAX,true)),0);
  for(const settings of [{},MAX])assert.ok(fromRest(pose(0,settings))<.01,'the first frame is the illustration');
  for(const time of [0,2.2,7.3,15]){
    const still=Live.sample(time,{hair:0,face:0,shirt:0,wind:1.5});
    assert.equal(still.active,false);assert.equal(still.blink,0);
    assert.ok(fromRest(pose(time,{hair:0,face:0,shirt:0,wind:1.5}))<1e-3);
  }
});

test('movement is visible, stays inside the canvas margin, and never folds the drawing',()=>{
  const sweep=settings=>{
    let reach=0,speed=0,fold=1,previous=null;
    for(let k=0;k<=1000;k++){
      const positions=pose(k*.02,settings);
      reach=Math.max(reach,fromRest(positions));
      if(previous)speed=Math.max(speed,apart(positions,previous)/.02);
      previous=positions;
      positions.forEach((p,index)=>{
        const m=meshes[index];
        for(let i=0;i<m.count;i++)assert.ok(p[i*2]>-Live.PADDING&&p[i*2]<ART_W+Live.PADDING&&p[i*2+1]>-Live.PADDING&&p[i*2+1]<ART_H+Live.PADDING);
        if(k%5)return;
        for(let q=0;q<m.triangles.length;q+=3){
          const a=m.triangles[q],b=m.triangles[q+1],c=m.triangles[q+2];
          const rest=(restX(m,b)-restX(m,a))*(restY(m,c)-restY(m,a))-(restX(m,c)-restX(m,a))*(restY(m,b)-restY(m,a));
          if(rest<1e-6)continue;
          fold=Math.min(fold,((p[b*2]-p[a*2])*(p[c*2+1]-p[a*2+1])-(p[c*2]-p[a*2])*(p[b*2+1]-p[a*2+1]))/rest);
        }
      });
    }
    return {reach,speed,fold};
  };
  const normal=sweep({}),strong=sweep(MAX);
  assert.ok(normal.reach>45&&normal.reach<64,'default reach '+normal.reach.toFixed(1)+' px');
  // Wind and hair at 150 % each would be 2.25 times the default if they simply multiplied.
  assert.ok(strong.reach>normal.reach*1.2&&strong.reach<normal.reach*1.6,'maximum reach '+strong.reach.toFixed(1)+' px');
  assert.ok(normal.speed<230&&strong.speed<330,'speeds '+normal.speed.toFixed(0)+' and '+strong.speed.toFixed(0)+' px/s');
  assert.ok(normal.fold>.8&&strong.fold>.7,'smallest triangle keeps '+strong.fold.toFixed(2)+' of its area');
});

test('roots, the collar and the lower edge of the artwork stay put',()=>{
  // Hair is rigid with the head down to where each strand comes free.
  for(const [name,free] of [['lockR',215],['lockL',300],['back',380],['top',190]]){
    const m=mesh(name);let roots=0;
    for(let i=0;i<m.count;i++)if(restY(m,i)<=free){roots++;assert.equal(m.rig[i*S+6],0);assert.equal(m.rig[i*S+11],0);}
    assert.ok(roots>20,name+' has a root');
  }
  // The neck follows the head at the jaw and the shoulders under the collar.
  const neck=mesh('neck');let low=0;
  for(let i=0;i<neck.count;i++){
    assert.ok(Math.abs(neck.rig[i*S+2]+neck.rig[i*S+3]-1)<1e-6);
    if(restY(neck,i)>=690){low++;assert.ok(neck.rig[i*S+2]<.02);}
    if(restY(neck,i)<=600)assert.equal(neck.rig[i*S+2],1);
  }
  assert.ok(low>0);
  const body=mesh('body');let edge=0;
  for(const time of [1,2.2,9,13.7]){
    const positions=Live.deform(body,Live.sample(time,MAX));
    for(let i=0;i<body.count;i++)if(restY(body,i)>=ART_H){edge++;assert.ok(Math.hypot(positions[i*2]-restX(body,i),positions[i*2+1]-restY(body,i))<1e-4);}
  }
  assert.ok(edge>40);
});

test('hair answers a gust late, toward screen left, and swings back past rest',()=>{
  const lock=mesh('lockR');let tip=0;
  for(let i=0;i<lock.count;i++)if(restY(lock,i)>restY(lock,tip))tip=i;
  const [start,rise]=Live.GUSTS[0];
  let left=[0,0],right=0,calm=0;
  for(let k=0;k<2000;k++){
    const time=k*.01,hair={face:0,shirt:0};
    const dx=Live.deform(lock,Live.sample(time,hair))[tip*2]-restX(lock,tip);
    if(dx<left[0])left=[dx,time];
    right=Math.max(right,dx);
    calm=Math.max(calm,Math.abs(Live.deform(lock,Live.sample(time,{...hair,wind:0}))[tip*2]-restX(lock,tip)));
  }
  assert.ok(left[0]<-40,'the tip swings '+(-left[0]).toFixed(1)+' px to the left');
  assert.ok(left[1]>start+rise&&left[1]<start+rise+1.5,'furthest at '+left[1].toFixed(2)+' s, after the gust is at full strength');
  assert.ok(right>4,'and '+right.toFixed(1)+' px past rest on the way back');
  assert.ok(calm>4&&calm<16,'without gusts the breeze still moves it: '+calm.toFixed(1)+' px');
});

const lowest=m=>{let tip=0;for(let i=0;i<m.count;i++)if(restY(m,i)>restY(m,tip))tip=i;return tip;};
const shiftX=(m,i,time,settings)=>Live.deform(m,Live.sample(time,settings))[i*2]-restX(m,i);

test('between gusts the air keeps moving: a breeze sways the hair and light puffs lift it',()=>{
  const lock=mesh('lockR'),tip=lowest(lock),hair={face:0,shirt:0};
  const ends=Live.GUSTS.map(([start,rise,hold,fall])=>start+rise+hold+fall);
  assert.equal(Live.PUFFS.length,Live.GUSTS.length);
  Live.PUFFS.forEach(([start,rise,fall,strength],index)=>{
    // Each puff comes in the calm after a gust, and is over before the next one or the seam.
    const until=index+1<Live.GUSTS.length?Live.GUSTS[index+1][0]:Live.DURATION-.6;
    assert.ok(strength>0&&start>ends[index]&&start+rise+fall<until,'puff '+index);
    assert.equal(Live.gustAt(start+rise),0,'a puff is not a gust: she does not lean or narrow her eyes');
    assert.ok(Live.idleAt(start+rise)>Live.idleAt(start)+strength*.6);
    let low=Infinity,high=-Infinity,still=0,longest=0;
    for(let time=ends[index]+.3;time<until-.1;time+=.02){
      const dx=shiftX(lock,tip,time,hair);low=Math.min(low,dx);high=Math.max(high,dx);
      if(Math.abs(shiftX(lock,tip,time+.02,hair)-dx)<.04){still+=.02;longest=Math.max(longest,still);}else still=0;
    }
    assert.ok(high-low>8,'the lock tip travels '+(high-low).toFixed(1)+' px in the calm after gust '+index);
    assert.ok(longest<.5,'and never hangs still for long ('+longest.toFixed(2)+' s)');
  });
  assert.equal(shiftX(lock,tip,6.4,{...hair,hair:0}),0,'hair movement off: no breeze either');
});

test('strands do not move as one piece: the far lock trails the near one and a wave runs down each',()=>{
  const near=mesh('lockR'),far=mesh('lockL'),a=lowest(near),b=lowest(far),hair={face:0,shirt:0};
  const [start,rise,hold,fall]=Live.GUSTS[0];
  let apartMost=0,nearPeak=[0,0],farPeak=[0,0];
  for(let time=start;time<start+rise+hold+fall;time+=.02){
    const x=shiftX(near,a,time,hair),y=shiftX(far,b,time,hair);
    apartMost=Math.max(apartMost,Math.abs(x-y));
    if(x<nearPeak[0])nearPeak=[x,time];if(y<farPeak[0])farPeak=[y,time];
  }
  assert.ok(nearPeak[0]<-35&&farPeak[0]<-35,'both locks stream out');
  assert.ok(farPeak[1]>nearPeak[1],'the far lock is furthest out at '+farPeak[1].toFixed(2)+' s, the near one at '+nearPeak[1].toFixed(2)+' s');
  assert.ok(apartMost>15,'and they are up to '+apartMost.toFixed(1)+' px out of step');
  // Half way down a lock and at its tip: part of the time they move in opposite directions.
  let mid=0;for(let i=0;i<near.count;i++)if(Math.abs(restY(near,i)-470)<Math.abs(restY(near,mid)-470))mid=i;
  for(const [settings,from,to,label] of [[{...hair,wind:0},1,19,'in the breeze'],[hair,start+rise,start+rise+hold,'in a gust']]){
    let opposite=0,count=0;
    for(let time=from;time<to;time+=.02){
      const tipStep=shiftX(near,a,time+.02,settings)-shiftX(near,a,time,settings),midStep=shiftX(near,mid,time+.02,settings)-shiftX(near,mid,time,settings);
      count++;if(tipStep*midStep<0)opposite++;
    }
    assert.ok(opposite/count>.12,'a wave runs down the lock '+label+' ('+(100*opposite/count).toFixed(0)+' % of the time)');
  }
});

test('eight blinks shut the eyes completely, away from the seam and from each other',()=>{
  const frames=atlas.eyes.left.frames.length,length=([, close,hold,open])=>close+hold+open;
  assert.equal(Live.BLINKS.length,8);
  assert.equal(Live.blinkAt(0),0);assert.equal(Live.blinkAt(Live.DURATION-1e-6),0);
  assert.equal(Live.blinkFrame(0,frames),0);assert.equal(Live.blinkFrame(1,frames),frames);assert.equal(Live.blinkFrame(7,frames),frames);
  Live.BLINKS.forEach((blink,index)=>{
    const [start,close,hold,open]=blink,end=start+length(blink);
    assert.ok(start>.5&&end<Live.DURATION-.5);
    if(index)assert.ok(start>=Live.BLINKS[index-1][0]+length(Live.BLINKS[index-1]),'blink '+index+' starts after the previous one ends');
    assert.ok(close<open,'lids fall faster than they rise');
    assert.equal(Live.blinkAt(start-1e-4),0);assert.equal(Live.blinkAt(start+close+hold/2),1);assert.ok(Live.blinkAt(end+1e-4)===0);
    let previous=0;
    for(let k=1;k<=40;k++){const value=Live.blinkAt(start+close*k/40);assert.ok(value>=previous);previous=value;}
    for(let k=1;k<=40;k++){const value=Live.blinkAt(start+close+hold+open*k/40);assert.ok(value<=previous+1e-12);previous=value;}
    // Whatever the frame timing, the closed frame is drawn at 60 and at 30 fps.
    for(const fps of [60,30])for(let offset=0;offset<10;offset++){
      let shut=false;
      for(let time=start-.1+offset/(10*fps);time<end+.1;time+=1/fps)shut=shut||Live.blinkFrame(Live.blinkAt(time),frames)===frames;
      assert.ok(shut,'blink '+index+' closes at '+fps+' fps');
    }
  });
  assert.equal(Live.sample(Live.BLINKS[0][0]+.1,{face:0}).blink,0,'no blinking with facial movement off');
});

test('breathing and wind start from calm and stay in range',()=>{
  const times=Array.from({length:4000},(_,k)=>k*.005);
  assert.equal(Live.breathAt(0),0);assert.equal(Live.gustAt(0),0);assert.equal(Live.idleAt(0),0);
  const breath=times.map(Live.breathAt);
  assert.ok(Math.min(...breath)>=0&&Math.max(...breath)<1.07);
  let peaks=0;for(let i=1;i<breath.length-1;i++)if(breath[i]>.8&&breath[i]>=breath[i-1]&&breath[i]>breath[i+1])peaks++;
  assert.equal(peaks,5,'five breaths per loop');
  const gust=times.map(Live.gustAt);
  assert.ok(Math.min(...gust)>-1e-9&&Math.max(...gust)>1&&Math.max(...gust)<1.4,'gusts surge and buffet');
  assert.equal(Live.gustAt(6),0,'still air between gusts');
  for(const [name,table] of Object.entries(Live.responseTables()))for(const kind of ['gust','idle']){
    assert.ok(table[kind].every(Number.isFinite),name+' '+kind);
    assert.equal(table[kind][0],0);assert.equal(table[kind][table[kind].length-1],0);
  }
});

test('a gust makes her narrow her eyes without closing them',()=>{
  const frames=atlas.eyes.left.frames.length;
  assert.equal(Live.squintAt(0),0);assert.equal(Live.squintAt(6),0,'eyes relax between gusts');
  let most=0;
  for(let k=0;k<4000;k++){
    const time=k*.005,value=Live.squintAt(time);
    assert.ok(value>=0&&value<=1);most=Math.max(most,value);
    if(Live.blinkAt(time)>0)continue;
    const lids=Live.sample(time,MAX).blink;
    assert.ok(lids<=Live.SQUINT*1.2+1e-9&&Live.blinkFrame(lids,frames)<frames/2,'narrowed, never shut, at '+time.toFixed(2)+' s');
    if(Live.gustAt(time)===0&&Live.gustAt(time-.8)===0)assert.equal(lids,0,'wide open in still air at '+time.toFixed(2)+' s');
  }
  assert.equal(most,1);
  Live.GUSTS.forEach(([start,rise,hold],index)=>{
    const during=start+rise+hold*.6;
    assert.equal(Live.blinkAt(during),0);
    assert.ok(Live.blinkFrame(Live.sample(during,{}).blink,frames)>=1,'gust '+index+' shows in her eyes');
    assert.equal(Live.sample(during,{wind:0}).blink,0);assert.equal(Live.sample(during,{face:0}).blink,0);
  });
  // The first gust is the strongest.
  const lids=Live.GUSTS.map(([start,rise,hold])=>Live.sample(start+rise+hold*.6,{}).blink);
  assert.ok(lids[0]>lids[1]&&lids[1]>lids[2]);
});

test('a gust leans on her: head and shoulders give way and the coat ripples',()=>{
  const travel=(name,settings)=>{
    const m=mesh(name);let far=0;
    for(let k=0;k<1000;k++){
      const positions=Live.deform(m,Live.sample(k*.02,settings));
      for(let i=0;i<m.count;i++)far=Math.max(far,Math.hypot(positions[i*2]-restX(m,i),positions[i*2+1]-restY(m,i)));
    }
    return far;
  };
  const breathing=travel('body',{wind:0}),windy=travel('body',{}),most=travel('body',MAX);
  assert.ok(breathing>1&&breathing<4,'breathing alone moves the coat '+breathing.toFixed(1)+' px');
  assert.ok(windy>breathing+3&&windy<12,'in the wind '+windy.toFixed(1)+' px');
  assert.ok(most>windy&&most<16,'at most '+most.toFixed(1)+' px');
  assert.ok(travel('face',{})>travel('face',{wind:0})+4,'the head gives way to the gust');
  const [start,rise,hold]=Live.GUSTS[0],peak=start+rise+hold*.6,pushed=Live.sample(peak,{});
  assert.ok(pushed.lean<-1.5&&pushed.headX<-1&&pushed.angle<0,'toward screen left, with the wind');
  assert.ok(pushed.cloth>.8);
  // Without a gust she only shifts her weight a little, and the coat hangs still.
  for(let k=0;k<400;k++){const calm=Live.sample(k*.05,{wind:0});assert.ok(Math.abs(calm.lean)<1.2);assert.equal(calm.cloth,0);}
  assert.ok(Math.abs(Live.sample(6,{}).lean)<1.2&&Live.sample(6,{}).cloth<.01);
  const unmoved=Live.sample(peak,{shirt:0});
  assert.ok(unmoved.cloth===0&&unmoved.lean===0,'clothing movement off: no ripple and no sway');
  // The ripple travels: neighbouring parts of the coat are not pushed in step.
  const body=mesh('body'),a=Live.deform(body,pushed).slice(),b=Live.deform(body,Live.sample(peak+.15,{})).slice();
  let forward=0,back=0;
  for(let i=0;i<body.count;i++){if(!body.rig[i*S+13])continue;const d=b[i*2]-a[i*2];if(d>.15)forward++;if(d<-.15)back++;}
  assert.ok(forward>20&&back>20,forward+' vertices move one way while '+back+' move the other');
});

test('the key moments used for GIF colours cover rest, a gust and closed eyes',()=>{
  const times=Live.KEY_TIMES;
  assert.equal(Live.Player.KEY_TIMES,times);
  assert.equal(times[0],0);
  assert.ok(times.every((time,index)=>time>=0&&time<Live.DURATION&&(!index||time>times[index-1])));
  assert.ok(times.some(time=>Live.blinkAt(time)===1));
  assert.ok(times.some(time=>Live.gustAt(time)>.8));
});
