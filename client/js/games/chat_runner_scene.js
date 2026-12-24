/* 灵跑 · 透视跑道和角色绘制。所有坐标均为舞台逻辑像素。 */
(function () {
  'use strict';
  const {clamp} = LSL.util;
  const mint = '#58ffe1', pink = '#ff627f', ink = '#130f35';
  const cellH=82;
  const heightOf = level => cellH*(level===1 ? 2 : level===0 ? 1 : .5);
  const cow = new Image();
  const face = new Image();

  // 73 × 83 原图中的小牛只占 (2,22) 起的 61 × 52。两处共用轮廓，留住眼内的白色高光。
  const cowOutline=new Path2D(
    'M8 31 Q6 20 10 22 L18 29 Q23 26 29 25 L32 22 L38 25 Q44 26 48 29 '+
    'L55 22 Q60 20 58 31 Q64 29 63 34 Q63 39 57 42 Q60 60 49 70 '+
    'Q45 74 32 74 Q18 74 15 69 Q5 60 8 42 Q2 39 2 33 Q2 29 8 31Z');
  function drawCow(ctx,x,y,height) {
    ctx.save();
    ctx.translate(x,y);
    ctx.scale(height/52,height/52);
    ctx.translate(-32.5,-48);
    ctx.clip(cowOutline);
    ctx.drawImage(cow,2,22,61,52,2,22,61,52);
    ctx.restore();
  }

  function cowSticker() {
    const sticker=document.createElement('canvas');
    sticker.width=61;
    sticker.height=52;
    sticker.setAttribute('role','img');
    sticker.setAttribute('aria-label','小牛表情');
    const paint=()=>drawCow(sticker.getContext('2d'),30.5,26,52);
    if (cow.naturalWidth) paint();
    else cow.addEventListener('load',paint,{once:true});
    return sticker;
  }

  LSL.createRunnerScene = function (canvas,backdrop) {
    const c = canvas.getContext('2d');
    let w, h, cx, horizon, line, laneWidth, portrait, dreamSky;
    const dream=new Image();
    dream.src='img/chat_runner/lanzhou-daydream.png';
    face.src = 'img/chat_runner/jiong.jpg';
    cow.src = 'img/chat_runner/cow.png';

    function path(points, fill, stroke, width = 2) {
      c.beginPath();
      for (const [x, y] of points) c.lineTo(x, y);
      if (fill) { c.closePath(); c.fillStyle = fill; c.fill(); }
      if (stroke) { c.strokeStyle = stroke; c.lineWidth = width; c.stroke(); }
    }
    function rect(x, y, wide, high, color) {
      c.fillStyle = color;
      c.fillRect(x, y, wide, high);
    }
    function gradient(top, bottom, stops) {
      const g = c.createLinearGradient(0, top, 0, bottom);
      stops.forEach((color, i) => g.addColorStop(i / (stops.length - 1), color));
      return g;
    }
    function glow(x, y, r, color) {
      const g = c.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, color); g.addColorStop(1, 'transparent');
      rect(x-r, y-r, r*2, r*2, g);
    }

    // 缓存夜景，切换屏幕方向或进入/退出幻想时才重绘。
    function resize(vertical) {
      portrait = vertical;
      canvas.width = backdrop.width = w = portrait ? 720 : 1280;
      canvas.height = backdrop.height = h = portrait ? 1200 : 720;
      cx = w / 2;
      horizon = portrait ? 645 : 322;
      line = h - (portrait ? 165 : 110);
      laneWidth = portrait ? 219 : 282;
      skyline(false);
    }

    function skyline(daydream) {
      dreamSky=daydream;
      rect(0, 0, w, h, gradient(0, horizon, ['#0e1034','#242161','#693aa1','#fa7599']));
      let seed = 110;
      const rnd = () => (seed = seed * 16807 % 2147483647) / 2147483647;
      for (let i=0;i<200;i++) {
        const x = Math.floor(rnd()*w), y = Math.floor(rnd()*horizon);
        rect(x,y,2,2,'#c9c5ff99');
        if (i%13 === 0) {
          rect(x-3,y,8,2,'#fffcd1'); rect(x,y-4,2,10,'#fffcd1');
        }
      }
      const sun = horizon-(daydream?96:32);
      glow(cx,sun,320,'#fc74b6bf');
      c.save();
      c.beginPath(); c.arc(cx,sun,daydream?98:117,0,Math.PI*2);
      if (daydream) {
        c.strokeStyle='#ffdfa8'; c.lineWidth=7; c.stroke();
        c.clip();
        c.drawImage(dream,cx-98,sun-98,196,196);
      } else {
        c.clip();
        const sunset = gradient(sun-117,sun+60,['#ffe697','#ff9473','#f650a5']);
        rect(cx-120,sun-118,240,60,sunset);
        for (let i=0;i<10;i++) rect(cx-120,sun-56+i*15,240,13-i,sunset);
      }
      c.restore();

      for (let j=0;j<3;j++) {
        for (let x=-15; x<w;) {
          const width = Math.floor(18+rnd()*43);
          const y = Math.round(horizon + 35 - (40+Math.abs(x-cx)/cx*165)*(.35+rnd()*.7) + j*30);
          const color = ['#64358f','#392673','#151846'][j];
          rect(x,y,width,horizon+80-y,color);
          if (rnd()<.55) {
            rect(x+6,y-10,width/2,10,color);
            rect(x+11,y-33,3,29,color);
            rect(x+11,y-33,3,3,'#ffaff1');
          }
          for(let a=x+6;a<x+width-4;a+=9) {
            for(let b=y+6;b<horizon+55;b+=12) {
              if (rnd()<.34) rect(a,b,4,6,rnd()<.7?'#a579f18c':'#ffc277ce');
            }
          }
          x += width+2;
        }
      }
      rect(0,horizon,w,h-horizon,gradient(horizon,h,['#372263','#161539','#090e29']));
      backdrop.getContext('2d').drawImage(canvas,0,0);
    }

    // d = 0 地平线，d = 1 发送线。道宽和物体落点共享这套投影。
    const span = d => laneWidth * (.4 + .6*d);
    const depth = d => horizon + (line-horizon)*d;
    function track(time, running) {
      const end = (h-horizon)/(line-horizon);
      const edge = (lane,d) => [cx+span(d)*lane,depth(d)];
      const strip = (a,b,color) => path([edge(a,0),edge(b,0),edge(b,end),edge(a,end)],color);
      strip(-1.5,1.5,gradient(horizon,h,['#57337e','#292461','#181b4d']));
      const outer=running?1.5:5;
      for(let a=-outer;a<=outer;a+=.5) path([edge(a,0),edge(a,end)],null,'#9383fa42',1.5);
      for(let i=0;i<18;i++) {
        const u = (i+time*6)%18/18;
        const d = u*u*end;
        rect(cx-outer*span(d),depth(d),2*outer*span(d),1+u,'#bb9aff30');
        for(const side of [-1,1]) {
          const a = .5*side;
          path([edge(a-.009,d),edge(a+.009,d),edge(a+.009,d+.07*u),edge(a-.009,d+.07*u)],'#dddfffcc');
          if (i%2===0) {
            path([edge(1.56*side,d),edge(1.56*side,d+.11*u)],null,'#ff87d8',3+u*3);
          }
        }
      }
      for(const side of [-1,1]) {
        strip(side*1.47,side*1.54,'#151737');
        c.shadowBlur=13; c.shadowColor='#27dcff';
        strip(side*1.445,side*1.47,'#72f7ff');
        c.shadowBlur=0;
      }
      glow(cx,horizon,108,'#ffa3c07a');
      if (running) {
        rect(cx-laneWidth*1.47,line-7,laneWidth*2.94,14,'#38fff52b');
        rect(cx-laneWidth*1.47,line-2,laneWidth*2.94,4,'#baffff');
      }
    }

    // 保留原图的像素头，身体由带关节的红工装、肩带、手套和靴子组成。
    function head() {
      if (!face.naturalWidth) return;
      c.save();
      c.translate(-81,-83); c.scale(.49,.49);
      path([[75,131],[108,113],[108,74],[127,55],[168,42],[213,44],[247,61],[274,101],
        [283,161],[265,186],[234,186],[211,215],[163,223],[117,226],[109,195],[88,188],[74,169]],ink);
      c.clip();
      c.imageSmoothingEnabled=false;
      c.drawImage(face,0,0);
      c.restore();
    }
    function limb(x,y,angle,arm,length=1) {
      c.save(); c.translate(x,y); c.rotate(angle);
      c.scale(1,length);
      const l = arm ? 26 : 32;
      rect(-12,-6,24,l+14,ink);
      rect(-9,-4,18,l+8,'#a32b43');
      rect(-9,-4,14,l-5,'#f35042');
      rect(-9,-4,5,l-7,'#ff9362');
      rect(-9,l-5,18,5,'#552342');
      rect(-11,l,arm?22:29,15,ink);
      rect(-8,l+1,arm?16:22,9,arm?'#ffb27a':'#493254');
      rect(-7,l+2,12,3,arm?'#ffe1ac':'#e87856');
      c.restore();
    }
    function hero(x,y,t,scale,jump,slide,lean) {
      const swing = Math.sin(t*16);
      c.save(); c.translate(x,y); c.scale(scale,scale);
      c.fillStyle = '#0a0c30aa';
      c.beginPath(); c.ellipse(0,0,54-jump*19,10,0,0,Math.PI*2); c.fill();
      // 滑铲时放平身体，保持头像比例。
      const tuck=slide;
      const lift=cellH*jump;
      c.translate(7*tuck,-82-lift+44*tuck-4*Math.abs(swing)*(1-tuck));
      c.rotate(lean*.12*(1-tuck)+tuck*1.48);
      c.scale(1-.21*tuck,1-.21*tuck);
      const stride = swing*.74*(1-tuck) + jump*.7;
      // 正面跑动时抬膝缩短投影，落脚保持在同侧。
      limb(-14,35,.12+stride*.16,false,1-.46*Math.max(0,swing)*(1-tuck)-jump*.33);
      limb(14,35,-.12+stride*.16,false,1-.46*Math.max(0,-swing)*(1-tuck));
      limb(-28,3,.48-stride*.5-.48*tuck,true,1-.32*Math.max(0,-swing));
      path([[-29,0],[-16,-12],[16,-12],[30,0],[26,42],[-26,42]],'#da3642',ink,5);
      rect(-23,2,44,25,'#fa6244');
      for (const s of [-1,1]) {
        rect(18*s-4,0,8,28,'#632635'); rect(18*s-3,2,5,16,'#ffc477');
      }
      rect(-4,3,5,28,'#79273e'); rect(-26,30,52,8,'#332342'); rect(-6,30,12,8,'#ffd780');
      rect(5,11,12,10,'#ad3545'); rect(5,11,12,3,'#ffe18e');
      limb(28,3,-.48-stride*.5+.48*tuck,true,1-.32*Math.max(0,swing));
      c.translate(-5+10*tuck, -9-36*tuck);
      c.rotate(-tuck*1.48);
      head();
      c.restore();
    }

    function card(x,y,s,text,level,good,angle=0) {
      c.save();
      c.translate(x,y); c.rotate(angle); c.scale(s,s);
      const color = good?mint:pink;
      const points = good ? [[-113,-28],[113,-28],[113,28],[-113,28]]
        : [[-113,-12],[-97,-28],[113,-28],[113,12],[97,28],[-113,28]];
      c.shadowBlur=18; c.shadowColor=color;
      c.lineJoin = 'round';
      path(points,good?'#07484b':'#591b41',color,4);
      c.shadowBlur=0;
      if (good) {
        if (level===1) path([[-93,-15],[-68,0],[-93,15]],color);
        else path([[-96,-10],[-90,-14],[-82,-9],[-74,-14],[-68,-10],[-68,0],[-82,14],[-96,0]],color);
      } else {
        path([[-99,12],[-84,-14],[-69,12]],color);
        rect(-86,-5,4,9,ink); rect(-86,6,4,3,ink);
      }
      c.textAlign='center'; c.textBaseline='middle';
      c.font='900 28px "Microsoft YaHei", sans-serif';
      c.fillStyle='#fff'; c.fillText(text,13,0,155);
      if (level) {
        c.fillStyle=color;
        c.fillText(level===1?'↑':'↓',92,0);
      }
      c.restore();
    }

    // 用光屏自身的透视投影标出起跳/滑铲区。墙底进入时，脚边和文字一起亮起。
    function actionZone(row,cue,d) {
      const start=wallDepth(cue.start);
      const near=Math.max(start,d);
      const color=cue.covered?mint:'#ffdc6e';
      const edge=(side,z)=>[cx+side*span(z),depth(z)];
      for (const lane of row.green.lanes) {
        const a=lane-.44, b=lane+.44;
        path([edge(a,near),edge(b,near),edge(b,1),edge(a,1)],
          color+(cue.now?'50':'20'));
        for (const side of [a,b]) path([edge(side,near),edge(side,1)],null,color,3);
        path([edge(a,near),edge(b,near)],null,color,4);
        if (cue.now || cue.covered) path([edge(a,1),edge(b,1)],null,color,9);
      }
    }
    const wallDepth=p=>p*(.7+.3*p);
    // 所有格子共用边界。红格连续铺底，绿格覆盖所选身位，不能从接缝穿过。
    function wall(state,cue) {
      const row=state.next;
      const {distanceAt}=LSL.runnerLevel;
      const end=distanceAt(state,row.at);
      const range=Math.min(state.practice?2.45:4.15,end-distanceAt(state,row.at-row.gap));
      const p=clamp(1-(end-state.distance)/range,0,1);
      if (!p) return;
      const d=wallDepth(p);
      const width=span(d);
      const scale=width/laneWidth;
      const y=depth(d);
      c.save();
      c.globalAlpha=clamp(p*6,0,1);
      const x0=cx-width*1.5;
      c.shadowBlur=18;
      c.shadowColor=row.green.greeting?mint:'#ff325f';
      rect(x0,y-3*cellH*scale,width*3,3*cellH*scale,row.green.greeting?'#096451':'#791a44');
      c.shadowBlur=0;
      c.font='900 '+Math.round((portrait?31:33)*scale)+'px "Microsoft YaHei", sans-serif';
      c.textAlign='center';
      c.textBaseline='middle';
      for (const item of row.items) {
        const {lanes,levels,good}=item;
        const left=cx+(lanes[0]-.5)*width;
        const bw=lanes.length*width;
        const x=left+bw/2;
        const ty=y-(levels[0]+2)*cellH*scale, bh=levels.length*cellH*scale;
        const middle=ty+bh/2;
        const color=item.taboo?'#ffd57a':good?'#8affca':'#ff6377';
        const fill=gradient(ty,ty+bh,item.taboo?['#302745','#080818','#211733']:good?['#89ffd2','#20ed9c','#00c996']:['#a42d50','#681635','#8d1e44']);
        rect(left,ty,bw,bh,fill);
        rect(left+1,ty+1,bw-2,2,color);
        rect(left+1,ty+bh-3,bw-2,2,color);
        rect(left+1,ty,2,bh,color);
        rect(left+bw-3,ty,2,bh,color);
        if (good) {
          const v=item.greeting?'✦':row.level===1?'↑':row.level===-1?'↓':'♥';
          if (item.greeting) c.font='900 '+Math.round(64*scale)+'px "Microsoft YaHei",sans-serif';
          c.fillStyle='#042d30';
          c.fillText(v,x-bw*.39,middle,width*.14);
          c.fillText(item.name,x,item.greeting?ty+bh*.26:middle,item.greeting?bw*.64:width*.67);
          c.fillText(v,x+bw*.39,middle,width*.14);
          c.strokeStyle='#ebfff7';
          c.lineWidth=4;
          c.strokeRect(left+3,ty+3,bw-6,bh-6);
        } else if (item.taboo) {
          c.save();
          c.translate(x,middle);
          c.scale(bw,bh);
          for (const side of [-1,1]) {
            for (let i=-4;i<=4;i++) {
              const a=i*.1,b=side*.44;
              path([[a-.04,b+.023],[a,b-.023],[a+.04,b-.023],[a,b+.023]],color);
            }
          }
          c.restore();
          c.save();
          c.fillStyle=color;
          c.font='900 '+Math.round(54*scale)+'px sans-serif';
          c.fillText('×',x,middle-bh*.23);
          c.fillStyle='#fff';
          c.fillText(item.name,x,middle,bw*.8);
          c.font='900 '+Math.round(25*scale)+'px "Microsoft YaHei",sans-serif';
          c.fillStyle=color;
          c.fillText('碰到即失败',x,middle+bh*.23,bw*.87);
          c.restore();
        } else if (item.cow && cow.naturalWidth) {
          drawCow(c,x,middle,bh*.86);
        } else {
          for(const side of [-1,1]) {
            const a=x+side*width*.44;
            path([[a-side*width*.035,middle-width*.06],[a,middle],
              [a-side*width*.035,middle+width*.06]],null,color,2);
          }
          c.fillStyle='#ffe6eb';
          c.fillText(item.name,x,middle,width*.75);
        }
      }
      c.restore();
      if (cue) {
        const start=clamp(1-(end-distanceAt(state,row.at-cue.lead))/range,0,1);
        actionZone(row,{...cue,start},d);
      }
    }

    function toolBadge(x,y,kind,k) {
      const magnet=kind==='magnet',color=magnet?'#ffa7f4':'#72eeff';
      c.save();
      c.translate(x,y);
      c.scale(k,k);
      glow(0,0,55,color+'ac');
      path([[-30,-17],[-17,-30],[17,-30],[30,-17],[30,17],[17,30],[-17,30],[-30,17]],'#191839',color,4);
      if (magnet) {
        path([[-13,-14],[-13,8],[-8,14],[8,14],[13,8],[13,-14]],null,'#ff68bb',10);
        for (const sign of [-1,1]) rect(13*sign-5,-18,10,9,'#fff');
      } else {
        path([[-17,-12],[0,-19],[17,-12],[14,7],[0,20],[-14,7]],'#1ca1dd',color,3);
        path([[-8,-2],[-1,5],[9,-7]],null,'#fff',4);
      }
      c.restore();
    }
    function shieldBubble(x,y) {
      c.save();
      glow(x,y,110,'#2cb6ff52');
      c.strokeStyle='#75edff';
      c.lineWidth=3;
      c.beginPath();
      c.ellipse(x,y,84,94,0,0,Math.PI*2);
      c.stroke();
      c.lineWidth=6;
      c.beginPath();
      c.ellipse(x,y,77,87,0,3.65,4.28);
      c.stroke();
      c.restore();
    }

    // 金币平贴跑道前进，提前穿线，让玩家在话题墙到达前看到工资入账。
    function salary(state,pose) {
      const row=state.next;
      if (!row?.coins) return;
      const {distanceAt}=LSL.runnerLevel;
      const start=distanceAt(state,row.at-row.gap);
      const progress=at=>{
        const end=distanceAt(state,at);
        return 1-(end-state.distance)/Math.min(4.15,end-start);
      };
      if (row.pickup) {
        const {at,kind}=row.pickup;
        const z=wallDepth(Math.max(0,progress(at)));
        for (const lane of row.green.lanes) {
          const side=lane>0?-1:1;
          toolBadge(cx+(lane+side*.32)*span(z),depth(z)+16,kind,.68+z*.4);
        }
      }
      for (const at of row.coins) {
        const p=progress(at);
        if (p<=0) continue;
        const z=wallDepth(p);
        const side=at===row.coins.at(-1)?1:-1;
        const magnetic=state.gear?.magnetUntil>at;
        // 吸附时额外一枚从路肩飞来，普通工资也会偏向玩家所在的道。
        const sources=magnetic && side===1?[...row.green.lanes,-1.6]:row.green.lanes;
        for (const lane of sources) {
          c.save();
          c.globalAlpha=Math.min(1,p*7);
          const pull=magnetic?p*p:0;
          const offset=lane===-1.6?-.37:side*.35;
          const x=(lane+(pose.x-lane)*pull+offset)*span(z);
          c.translate(cx+x,depth(z)+7-32*Math.sin(p*Math.PI)*pull);
          const k=.55+.55*z;
          c.scale(k,k);
          glow(0,0,45,'#ffbe29cc');
          rect(-14,-23,28,48,'#813312');
          rect(-22,-15,44,32,'#813312');
          rect(-13,-22,26,43,'#fff4a0');
          rect(-20,-14,40,28,'#ffed79');
          rect(-12,-17,24,34,'#ffaf23');
          rect(-16,-11,32,22,'#ffaf23');
          c.fillStyle='#974011';
          c.textAlign='center';
          c.textBaseline='middle';
          c.font='900 25px sans-serif';
          c.fillText('¥',0,2);
          rect(-17,-20,13,3,'#fff');
          rect(-12,-25,3,13,'#fff');
          c.restore();
        }
      }
    }

    function rushTrack(state) {
      const base=depth(1);
      for (let i=0;i<24;i++) {
        const d=(i*.618+state.distance*1.3)%1;
        const offset=1.62+(i%5)*.23;
        const side=i%2===0?1:-1;
        path([[cx+span(d)*offset*side,depth(d)],
          [cx+span(d+.07)*offset*side,depth(d+.07)]],null,i%3?'#ffa44299':'#ff528877',2);
      }
      const approach=LSL.runnerLevel.rushGap*4;
      for (let i=state.rushRows.length-1;i>=state.rushIndex;i--) {
        const row=state.rushRows[i], left=row.at-state.time;
        if (left>approach) continue;
        const p=1-left/approach, d=p*(.6+.4*p);
        const s=span(d)/laneWidth*(portrait ? .9 : 1);
        for (const item of row.items) {
          const x=cx+item.lane*span(d), y=depth(d);
          const top=y-(item.level===1?165:item.level===-1?36:92)*s;
          const color=item.fragment?'#f0e8ff':item.good?mint:pink;
          c.save();
          c.globalAlpha=item.fragment ? .24+.76*p : Math.min(1,.5+p*1.2);
          rect(x-1,top,2,y-top,color);
          rect(x-70*s,y-2,140*s,4,color);
          if (item.fragment) {
            c.translate(x,top); c.scale(s,s);
            const half=portrait?114:134;
            c.shadowColor='#dddfff'; c.shadowBlur=10;
            rect(-half,-35,half*2,70,gradient(-35,35,['#fff','#f5f4ffed','#c9cbffbd']));
            c.shadowBlur=0;
            c.strokeStyle='#fff'; c.lineWidth=3; c.strokeRect(-half,-35,half*2,70);
            for (const side of [-1,1]) {
              rect(side*(half-9)-3,-25,6,50,'#999cd4');
              rect(side*(half-9)-3,-10,6,20,'#fff');
            }
            c.fillStyle='#302556';
            c.textAlign='center'; c.textBaseline='middle'; c.font='900 30px "Microsoft YaHei",sans-serif';
            c.fillText(item.name,0,0,174);
          } else {
            if (!item.good) {
              rect(x-110*s,y-220*s,220*s,220*s,'#fd31533d');
              rect(x-110*s,y-220*s,220*s,4,pink);
            }
            card(x,top,s,item.name,item.level,item.good);
          }
          c.restore();
        }
      }
      rect(cx-1.47*laneWidth,base-3,laneWidth*2.94,6,'#ffb869');
    }

    const guise=new Image();
    guise.src='img/chat_runner/lanzhou.png';
    // 心魔悬在光屏上沿。腿、飞踢和状态栏使用同一形态配色。
    function demon(state,pose) {
      const b=state.boss,t=state.time,form=b.form;
      const color=form?.color||pink;
      const cy=(portrait?412:184)+Math.sin(t/260)*5;
      const size=portrait?1.44:.91;
      c.save();
      c.translate(cx,cy);
      c.scale(size,size);
      glow(0,3,118,'#f82c91c9');
      c.lineWidth=3;
      c.strokeStyle=color;
      c.setLineDash([24,7,3,7]);
      c.lineDashOffset=-t*.04;
      c.beginPath();c.ellipse(0,0,74,42,0,0,Math.PI*2);c.stroke();
      c.setLineDash([]);
      for (const side of [-1,1]) {
        c.save();
        c.scale(side,1);
        path([[25,8],[59,-21],[94,-15],[119,-32],[102,1],[81,2],[91,18],[59,13],[42,26]],'#270d44',pink,3);
        path([[47,11],[77,-7],[97,-8]],null,color,3);
        path([[16,-18],[46,-49],[42,-19],[28,-5]],'#240b36',pink,3);
        c.translate(11,37);
        c.rotate(.18*side*Math.sin(t/230)-.12);
        const legs=form?.name==='黑丝'?'#251634':form?.name==='白丝'?'#fff':'#ffc2a0';
        rect(-8,-3,15,36,ink);
        rect(-6,0,11,30,legs);
        rect(-7,26,20,9,ink);
        rect(-5,26,16,6,legs);
        c.restore();
      }
      path([[-23,14],[23,14],[33,46],[-33,46]],'#432657','#ff779b',3);
      if (guise.naturalWidth) {
        c.imageSmoothingEnabled=false;
        c.drawImage(guise,-39,-35,78,72);
      }
      rect(-18,-2,35,5,'#6d133abb');
      for (const dx of [-14,9]) rect(dx,-2,7,4,'#ff3841');
      c.restore();
      if (t-b.lastShot>=100 || t<b.lock) return;
      // 水柱沿角色的真实位置瞄准心魔，留出光屏中央的文字。
      const side=pose.x<-.35?-1:1;
      const x=cx+pose.x*laneWidth+side*58,y=line-cellH*(1+pose.jump-.5*pose.slide)-7;
      const ty=cy+size*22;
      const hot=b.power>t;
      c.save();
      c.lineCap='round';
      c.beginPath();c.moveTo(x,y);
      const bend=side*(portrait?150:215);
      c.bezierCurveTo(x+bend,y-145,cx+bend*1.7,ty+35,cx,ty);
      for(const [wide,paint] of [[hot?32:22,hot?'#ffbd4577':'#0276e88a'],[12,hot?'#ffdf56':'#24e1ff'],[4,'#ffffff']]) {
        c.strokeStyle=paint;c.lineWidth=wide;c.stroke();
      }
      c.setLineDash([8,35]);
      c.lineDashOffset=-t*.52;c.lineWidth=8;c.stroke();
      for (let i=0;i<14;i++) {
        const u=(t/265+i/14)%1,a=i*2.4;
        rect(cx+Math.cos(a)*u*60,ty+Math.sin(a)*u*37+u*u*18,5,6,i%2?mint:'#fff');
      }
      c.restore();
    }

    function cannon(state,pose) {
      const side=pose.x<-.35?-1:1;
      c.save();
      c.translate(cx+pose.x*laneWidth,line-cellH*(1+pose.jump-.5*pose.slide));
      c.scale(side,1);
      c.translate(44,8);
      c.rotate(.75);
      const locked=state.boss.lock>state.time;
      rect(-12,-27,25,46,ink);
      rect(-8,-21,17,36,locked?'#c67ccd':'#30ccff');
      rect(-4,-19,5,29,'#e9ffff');
      rect(-15,-25,31,12,ink);
      rect(-12,-23,25,7,locked?'#fd4a90':'#ffcf54');
      rect(-12,7,24,8,ink);
      c.restore();
    }

    function wave(state) {
      const row=state.next,attack=row.wave;
      if(!attack) return;
      const u=1-(attack.at-state.time)/(row.gap/2);
      const d=wallDepth(.47+.53*u),size=span(d),rh=cellH*size/laneWidth;
      const y=depth(d);
      c.save();
      c.textAlign='center';c.textBaseline='middle';
      for(const {lane,level,kind} of attack.cells) {
        const x=cx+lane*size,cy=y-(level+1.5)*rh;
        c.save();c.translate(x,cy);
        const kick=kind==='飞踢',fruit=kind==='可可果';
        const color=kick?'#ff627f':fruit?'#ffbd5d':'#de8aff';
        const width=kick?size*.93:size*.65;
        rect(-width/2,-rh*.45,width,rh*.9,kick?'#560e35da':'#1a1038e8');
        c.strokeStyle=color;c.lineWidth=3;c.strokeRect(-width/2,-rh*.45,width,rh*.9);
        const z=rh/78;
        c.scale(z,z);
        if(kick) {
          c.translate(-20,0);c.rotate(.22+u*.25);
          const fill=state.boss.form.name==='黑丝'?'#2e1947':state.boss.form.name==='白丝'?'#fff':'#ffc49e';
          for (const n of [0,1,2]) rect(-91+n*6,-16+n*13,43-n*6,4,'#fb7290');
          path([[-44,-19],[10,-25],[22,-6],[44,-6],[55,1],[54,17],[42,23],[0,23],[-13,12],[-42,14]],fill,'#ff96ab',4);
          path([[13,-21],[5,-4],[4,14]],null,'#b47492',3);
          c.rotate(-.22-u*.25);
          c.font='900 27px sans-serif';c.fillStyle='#fff';c.fillText('踢',101,0);
        } else {
          if (fruit) {
            c.translate(-52,0);
            c.beginPath();c.ellipse(0,3,16,24,.48,0,Math.PI*2);c.fillStyle='#af512a';c.fill();c.stroke();
            path([[4,-16],[10,-30],[27,-27],[13,-17]],'#97f67b');
            path([[4,-14],[-7,-3],[-11,17]],null,'#ffcb66',4);
            c.translate(52,0);
          } else {
            c.beginPath();c.moveTo(-57,20);c.bezierCurveTo(-5,18,-80,-12,-27,-23);c.stroke();
          }
          c.font='900 26px sans-serif';c.fillStyle=color;c.fillText(kind,18,0);
        }
        c.restore();
      }
      c.restore();
    }

    function draw(state, pose, time, cue, daydream) {
      const showDream=daydream && dream.naturalWidth>0;
      if (dreamSky!==showDream) skyline(showDream);
      const ready = state.mode==='ready';
      c.clearRect(0,0,w,h);
      if (state.mode==='select') return;
      track(time,!ready);
      if (ready) {
        const gap = portrait?201:314;
        for (const side of [-1,1]) {
          card(cx+side*gap, (portrait?615:403)+Math.sin(time*2+side)*5,portrait ? .85 : 1,
            state.boss?(side<0?'水柱连射':'双倍伤害'):state.gear?(side<0?'工资磁铁':'防撞护盾'):state.build?(side<0?'领工资':'选技能'):state.stage===2?(side<0?'拼豆':'星露谷'):(side<0?'日常趣事':'高中故事'),0,state.stage>=2 || side<0,side*.085);
        }
        if (state.gear && !state.boss) {
          for (const side of [-1,1]) toolBadge(cx+side*gap,portrait?551:337,side<0?'magnet':'shield',.92);
        }
        hero(cx,portrait?805:513,time,portrait?1.43:1.26,0,0,0);
        return;
      }

      if (state.boss) demon(state,pose);
      if (state.phase==='rush') rushTrack(state);
      else if (state.next) { wall(state,cue); salary(state,pose); }
      if (state.next?.wave) wave(state);
      const x = cx+pose.x*laneWidth;
      rect(x-65,line-5,130,10,'#edffff');
      hero(x,line,time,1,pose.jump,pose.slide,pose.lean);
      if (state.boss) cannon(state,pose);
      if (state.gear?.shield || state.boss?.power>state.time) shieldBubble(x,line-heightOf(pose.level));
      // 每个括号代表实际参与判定的一格。
      for (const level of LSL.runnerWalls.body[pose.level]) {
        const bottom=line-cellH*(level+1)-5;
        const top=bottom-cellH+10;
        for (const side of [-1,1]) {
          const a=x+side*68;
          path([[a-side*8,top],[a,top],[a,bottom],[a-side*8,bottom]],null,'#abffff',3);
        }
      }
      if (state.result) {
        const age = state.time-state.result.at;
        if (age<600) {
          for(let i=0;i<14;i++) {
            const a = i*2.4;
            const r = 57+age*.18;
            c.globalAlpha=1-age/600;
            rect(cx+state.result.lane*laneWidth+Math.cos(a)*r,line-heightOf(state.result.level)+Math.sin(a)*r,7,7,
              state.result.blocked?'#72eeff':state.result.fragment?'#ddd6ff':state.result.good ? mint : pink);
          }
          c.globalAlpha=1;
        }
      }
    }
    return {resize,draw,cowSticker};
  };
})();
