/* Bind the live player to the wallpaper and its property listener. */
(function () {
  const settings={enabled:true,hair:1,face:1,shirt:1,wind:1,speed:1,fps:60};
  const flags={host:false,hidden:false};
  let player;
  window.applySachiMotionSettings=function (values) {
    Object.assign(settings,values);
    if(!player)return;
    player.setOptions(settings);
    if(settings.enabled)player.play();else player.stop();
  };
  window.suspendSachiMotion=function (reason,value) {flags[reason]=value;if(player)player.suspend(reason,value);};
  const canvas=document.getElementById('sachi-motion');
  const fallback=document.getElementById('sachi-static');
  const root=document.getElementById('wallpaper');
  try {
    const atlas=SachiLiveAtlas,padding=SachiLive.PADDING;
    // Draw at the size the character is shown, so line art stays crisp on
    // large and high-density screens (capped: the artwork itself is 708 px wide).
    const sharpness=()=>{
      const scale=(window.sachiLayout?.state?.scale||1)*(window.devicePixelRatio||1);
      return Math.min(2,Math.max(1,Math.ceil(scale*4-.01)/4));
    };
    player=new SachiLive.Player(canvas,atlas,{...settings,framing:'art',padding,resolution:sharpness()});
    canvas.style.inset='auto';
    canvas.style.left=(atlas.artBounds[0]-padding)+'px';
    canvas.style.top=(atlas.artBounds[1]-padding)+'px';
    canvas.style.width=(atlas.artBounds[2]+2*padding)+'px';
    canvas.style.height=(atlas.artBounds[3]+2*padding)+'px';
    window.sachiPlayer=player;
    for(const [reason,value] of Object.entries(flags))player.suspend(reason,value);
    const reduced=window.matchMedia('(prefers-reduced-motion: reduce)');
    const updateReduced=()=>player.suspend('reduced-motion',reduced.matches);
    if(reduced.addEventListener)reduced.addEventListener('change',updateReduced);
    updateReduced();
    root?.addEventListener('wallpaperresize',()=>player.setResolution(sharpness()));
    player.loaded.then(()=>{
      canvas.hidden=false;fallback.hidden=true;
      player.setOptions(settings);
      if(settings.enabled)player.play();
    }).catch(error=>{player.destroy();console.warn('Sachi motion unavailable; keeping the original image.',error);});
  } catch(error) {console.warn('Sachi motion unavailable; keeping the original image.',error);}
})();
