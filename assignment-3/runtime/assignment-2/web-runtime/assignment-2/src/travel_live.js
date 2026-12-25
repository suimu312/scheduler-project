;(function(){
 const places={
 北京:[39.90,116.40,'故宫','e/ef','The_Forbidden_City_-_View_from_Coal_Hill.jpg','Pixelflake','by-sa/3.0'],
 成都:[30.66,104.07,'成都天际线','7/74','雪山下的成都市天际线_Chengdu_skyline_with_snow_capped_mountains.jpg','FISU','by/3.0'],
 杭州:[30.27,120.15,'西湖','1/17','West_Lake,_Hangzhou_2025.jpg','Takashishin','by/4.0']
 };
 const el=id=>document.getElementById(id);
 function link(text,href){
   const a=document.createElement('a');a.textContent=text;a.href=href;a.target='_blank';a.rel='noopener noreferrer';return a;
 }
 async function update(){
   const box=el('live-travel');
   if(!box)return;
   box.replaceChildren();
   const city=el('custom-city').value.trim()||el('destination').value;
   if(!Object.hasOwn(places,city))return;
   const [lat,lon,title,dir,name,author,license]=places[city];
   const file=encodeURIComponent(name);
   const photo=new Image(), weather=document.createElement('p'), caption=document.createElement('p');
   box.className='card';
   photo.alt=title+'实景';photo.style.cssText='width:100%;max-height:320px;object-fit:contain;border-radius:12px';
   photo.referrerPolicy='no-referrer';
   photo.onerror=()=>{photo.replaceWith('实景图片暂不可用，请查看下方来源。')};
   photo.src='https://thumb.wikimedia.org/wikipedia/commons/thumb/'+dir+'/'+file+'/960px-'+file;
   caption.append(link(title+' · '+author+' / Wikimedia Commons','https://commons.wikimedia.org/wiki/File:'+file),' · ',
      link('CC '+license.toUpperCase().replace('/',' '),'https://creativecommons.org/licenses/'+license+'/'));
   weather.textContent=city+' · 正在获取当前天气…';
   box.append(weather,link('天气数据 © Open-Meteo · CC BY 4.0','https://open-meteo.com/'),photo,caption);
   try{
     const response=await fetch('https://api.open-meteo.com/v1/forecast?latitude='+lat+'&longitude='+lon+'&current=temperature_2m,precipitation,wind_speed_10m&timezone=Asia%2FShanghai',{signal:AbortSignal.timeout(9000),referrerPolicy:'no-referrer'});
     if(!response.ok)throw Error();
     const {current:c}=await response.json();
     if(![c.temperature_2m,c.precipitation,c.wind_speed_10m].every(Number.isFinite)||!c.time)throw Error();
     weather.textContent=city+' · '+c.time.replace('T',' ')+' 北京时间 · 当前天气（模型估计） '+c.temperature_2m+' °C · 降水 '+c.precipitation+' mm · 风速 '+c.wind_speed_10m+' km/h。'+(c.precipitation>0?'带好雨具。':'')+(c.temperature_2m<12?'建议携带保暖外套。':c.temperature_2m>28?'建议补水防晒。':'建议分层穿衣。')+'这不是出行日预报。';
   }catch{weather.textContent=city+' · 当前天气不可用，出行前请另行核实当地预报。'}
 }
 function start(){el('generate')?.addEventListener('click',()=>setTimeout(update,0));setTimeout(update,0)}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
