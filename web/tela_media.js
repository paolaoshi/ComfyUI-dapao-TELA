import {mountStudio} from "./tela_run.js";
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

// This module touches only the media controls of DapaoTelaMagi2Media.
const NODE = "DapaoTelaMagi2Media", STUDIO="DapaoTelaMagi2Studio";
const ORIGINAL="DapaoMagi2OriginalStudio";
const supports=n=>n.comfyClass===NODE||n.comfyClass===STUDIO||n.comfyClass===ORIGINAL;
const PANEL_HEIGHT = 622;
const MODE = ["文生视频","首帧图生","多模态参考","首帧＋多模态"];
const TRACK = ["生成声音","锁定整轨","前段原声＋续声"];
const TYPES = ["image","video","audio"];
const NAME = {image:"图片",video:"视频",audio:"独立音频"};
const LIMIT = {image:50,video:10,audio:10};
const PREFIX = {image:"figure_",video:"video_",audio:"audio_"};
const ACCEPT = {image:"image/png,image/jpeg,image/webp,image/bmp,image/gif,image/avif,.tif,.tiff",video:"video/*,.mkv,.mov,.avi",audio:"audio/*,.m4a,.flac,.wav"};
const widgets = (node, key) => node?.widgets?.find(w=>w.name===key);
const read = (node,key) => widgets(node,key)?.value;
const panels = new WeakMap();
const base = s => (s||"").split(/[\\/]/).at(-1);
const videoPattern=/\.(mov|mp4|avi|webm|mkv|m4v|flv|mpeg|mpg|ts|m2ts)$/i;
const cat = f => /\.(png|jpe?g|webp|bmp|tiff?|gif|avif)$/i.test(f.name) ? "image"
    : videoPattern.test(f.name) ? "video"
    : /\.(wav|mp3|m4a|flac|aac|opus|ogg|wma|aiff?|mka)$/i.test(f.name) ? "audio"
    : null;
function view(file) {
    const words = file.replace(/\\/g,"/").split("/"), filename=words.pop();
    return api.apiURL("/view?"+new URLSearchParams({filename,subfolder:words.join("/"),type:"input"}));
}
function write(node,key,val) {
    const w=widgets(node,key);
    if(!w || val===w.value)return;
    w.value=val;
    w.callback?.(val,app.canvas,node);
}
function elem(tag,cls="",str=""){
    const x=document.createElement(tag);
    if(cls)x.className=cls;
    if(str)x.textContent=str;
    return x;
}
function button(text, fn, cls="", title=""){
    const b=elem("button",cls,text);
    b.type="button";b.title=title||text;
    b.onclick=ev=>{ev.preventDefault();ev.stopPropagation();fn(ev);};
    return b;
}
const css=":host{display:block;box-sizing:border-box;height:100%;min-width:0;color:#d4e2eb;color-scheme:dark;font:13px/1.45 \"Microsoft YaHei UI\",\"Microsoft YaHei\",sans-serif;--blue:#20bce5;--edge:#344752;--soft:#94aab9;--bg:#111b25;--focus:#15374a;overscroll-behavior:contain}\n*{box-sizing:border-box;scrollbar-color:#475868 transparent;scrollbar-width:thin}\nmain{height:100%;min-height:0;display:flex;gap:8px;flex-direction:column;padding:5px 1px 1px}\nbutton,input,select{font:inherit;color:inherit}button,select{cursor:pointer}button{background:transparent;border:0;padding:4px 8px;border-radius:5px;white-space:nowrap}\nbutton:hover,button:focus-visible{color:#fff;background:#2d4558}button:disabled{opacity:.48;cursor:default}\ninput,select{min-width:0;border-radius:5px;border:1px solid #42505c;background:#121d26;padding:4px 6px}\nbutton:focus-visible,select:focus-visible,input:focus-visible,.editor:focus,.drop:focus-visible{outline:1px solid var(--blue);outline-offset:-1px}\n[hidden]{display:none!important}\n.top,.footer,.row,.caption{display:flex;align-items:center;gap:7px}\n.top,.footer,.caption{justify-content:space-between}\n.top{color:var(--blue);font-size:13px;min-height:24px}\n.top b{font-weight:600;display:inline-flex;align-items:center;gap:7px}\n.top b:before{content:\"\";width:6px;height:6px;background:var(--blue);border-radius:50%}\nsmall,.footer,.caption{color:var(--soft);font-size:12px}\nnav{display:flex;border:1px solid #384e5f;border-radius:8px;background:#142030;overflow:hidden;min-height:34px}\nnav button{flex:1;border-radius:0;font-size:14px;font-weight:600;transition:background .13s}\nnav button.on,nav button.on:hover{color:#90daeb;background:#172936;box-shadow:inset 0 -2px #56a7bb}\n.primary{background:#13abd5;color:#062230;font-weight:650}\n.primary:hover{background:#36c4e9;color:#03202b}\n.depot{display:grid;gap:7px;padding:7px;background:var(--bg);border-radius:8px;border:1px solid var(--edge)}\n.duo{display:grid;grid-template-columns:1fr 1fr;gap:7px}\n.drop{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:5px;border:1px dashed #3b5567;border-radius:6px;background:#101a24;color:#dceaf6;outline:0;cursor:pointer;position:relative;min-height:118px}\n.drop:hover,.drop.over,.depot.over{border-color:var(--blue);background:var(--focus)}\n.drop b{font-weight:580}.drop .icon{display:flex;align-items:center;color:var(--blue)}\n.drop svg{width:21px;height:21px}\n.drop small{font-size:12px;color:#92aabc}\n.drop.wide{align-items:flex-start;padding:14px 19px;min-height:108px}\n.drop.wide .row{font-weight:600}\n.drop.mini{min-height:99px}.drop.mini svg{width:17px}\n.shelf{display:grid;grid-template-columns:repeat(auto-fill,minmax(106px,1fr));gap:7px;max-height:231px;overflow:auto}\n.card{position:relative;min-width:0;border:1px solid #405161;background:#0c141c;border-radius:6px;overflow:hidden;display:flex;flex-direction:column}\n.card:hover,.card:focus-within{border-color:#59bcda}\n.card.disabled{border-style:dashed;opacity:.57}\n.card .media{padding:0;display:flex;flex-direction:column;align-items:center;justify-content:center;position:relative;width:100%;height:82px;overflow:hidden;color:#c7dfef}\n.duo .card .media{height:109px}\n.media img,.media video{width:100%;height:100%;object-fit:cover;object-position:center;pointer-events:none}.card:hover .media img,.card:hover .media video,.media:focus-visible img,.media:focus-visible video{object-fit:contain}.card:hover .media{background:#0a121a}.depot.over{outline:2px solid #45d8ec;outline-offset:-3px}\n.media audio{display:none}\n.media .wave{font-size:24px;letter-spacing:3px;line-height:1.3;color:var(--blue)}\n.media .badge,.media .duration{position:absolute;font-size:11px;padding:2px 5px;background:#08131fd9;color:#cceefb;border-radius:4px;line-height:1.3}\n.media .badge{top:4px;left:4px}.media .duration{right:4px;bottom:4px}\n.media .badge.cyan{color:#55d8fc}\n.tools{display:none;position:absolute;z-index:2;right:3px;top:3px;gap:2px;max-width:100%;background:#0a1727ee;border-radius:5px}\n.card:hover .tools,.card:focus-within .tools{display:flex}\n.tools button{padding:2px 5px;font-size:15px;min-width:22px}\n.name{width:100%;text-align:left;overflow:hidden;text-overflow:ellipsis;background:#192937;padding:4px 6px;font-size:11px;color:#c1d3de;border-radius:0;min-height:25px}\n.name:hover{background:#2e4758}\n.audioRow{display:flex;justify-content:space-between;align-items:center;gap:4px;height:27px}\n.audioRow span{color:#9bbacf;font-size:12px}\n.audioRow select{max-width:65%;padding:2px 4px;font-size:12px;background:#182935}\n.copy{display:flex;flex-direction:column;min-height:114px;flex:1;border-radius:7px;background:#1b2936;border:1px solid #314454;overflow:hidden}\n.copy:focus-within{border-color:#278cb0}\n.caption{padding:7px 11px 3px;color:#93b3c7}\n.caption strong{color:#cfdeeb;font-size:13px}\n.editor{font:14px/1.74 \"Microsoft YaHei UI\",\"Microsoft YaHei\",sans-serif;min-height:62px;flex:1;overflow:auto;padding:8px 12px 12px;white-space:pre-wrap;overflow-wrap:anywhere;cursor:text;user-select:text;-webkit-user-select:text;color:#ebf0f4;caret-color:#53d8ff}\n.editor:empty:before{content:attr(data-hint);color:#7892a5;pointer-events:none;white-space:pre-line}\n.editor:focus{outline:none}\n.chip{display:inline-flex;vertical-align:middle;align-items:center;gap:4px;font-size:12px;line-height:20px;padding:1px 5px;border-radius:5px;border:1px solid #357497;background:#16425d;color:#95e4ff;cursor:pointer}\n.chip img,.chip video{height:20px;width:26px;object-fit:cover;border-radius:3px}\n.missing,.warn{color:#ffbf88}\n.footer{min-height:28px;gap:5px}.footer span{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.link{color:#9cd8ed}\ndialog{z-index:10000;border:1px solid #435968;border-radius:13px;background:#13202d;color:#e0eaf0;width:min(690px,90vw);max-height:90vh;padding:18px;overflow:auto;box-shadow:0 14px 70px #000a}\ndialog::backdrop{background:#05090ebd}\ndialog h3{margin:0;font-size:16px}dialog .head{margin-bottom:14px;justify-content:space-between}dialog .head strong{max-width:90%;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}\ndialog .buttons{justify-content:flex-end;flex-wrap:wrap;margin-top:14px}dialog .buttons button{padding:7px 14px}\ndialog .box{border:1px solid #324956;border-radius:8px;background:#0e1822;padding:10px;margin-top:12px}\ndialog .choice{display:grid;grid-template-columns:112px minmax(0,1fr);row-gap:9px;align-items:center;margin:10px 0}\ndialog .choice span{color:#a7bfd0}\ndialog .preview{background:#080e14;display:block;max-width:100%;max-height:39vh;margin:0 auto;border-radius:6px}\ndialog audio{width:100%}\ndialog .strip{margin:14px 0 5px;display:block;width:100%;height:115px;background:#0c151e;border-radius:6px;touch-action:none;cursor:crosshair;outline:none}\ndialog .marks{display:flex;justify-content:space-between;color:#8fa7bd;font-size:12px}\ndialog .times{margin:10px 0;display:flex;flex-wrap:wrap;align-items:center;gap:8px}\ndialog .times input{width:100px;font-variant-numeric:tabular-nums}dialog button.btn{border:1px solid #375266;background:#203546}dialog button.btn:hover{background:#30516a}\ndialog .danger:hover{background:#712d39}\ndialog .msg{min-height:18px}\n@media (pointer:coarse){.tools{display:flex}}\n.miniWave{width:91%;height:40px;pointer-events:none}\n";

const firstFrameCSS=`
.depot{min-width:0;container-type:inline-size}
.multi{display:grid;grid-template-columns:clamp(158px,25%,200px) minmax(0,1fr);gap:12px}
.frameSlot,.refSlot{display:grid;grid-template-rows:minmax(110px,1fr) 25px;gap:6px;min-width:0}
.frameSlot{align-self:start;grid-template-rows:110px 25px}
.frameSlot .drop{min-height:0;min-width:0;border-color:#786f5b;gap:5px}
.frameSlot .drop .icon,.frameSlot .media .badge{color:#d3c5a5}
.frameSlot .drop svg{width:17px;height:17px}
.frameSlot .drop b{font-size:13px;font-weight:550}
.frameSlot .drop:hover,.frameSlot .drop:focus-visible,.overFrame .frameSlot .drop{border-color:#c1ad82;background:#15212c}
.frameSlot .drop:focus-visible{outline:1px solid #c1ad82;outline-offset:-2px}
.frameSlot .card:not(:hover):not(:focus-within){border-color:#786f5b}
.frameSlot .frameHint{display:flex;justify-content:center;align-items:center;gap:5px;padding:0 3px;font-size:12px;color:var(--soft)}
.frameSlot button.frameHint{color:#9cbccc}
.frameSlot button.frameHint:hover{color:#e1edf5}
.frameHint img{width:21px;height:21px;object-fit:cover;border-radius:4px}
.refSlot .audioRow{height:25px;flex-wrap:wrap;overflow:hidden}
.refSlot .shelf{grid-template-columns:repeat(auto-fill,minmax(min(106px,100%),1fr))}
.refSlot .drop.wide{min-width:0;padding:10px 14px;white-space:normal;text-align:left}
.refSlot .drop.mini{white-space:normal}
.depot.overFrame{border-color:var(--edge);outline:0;background:var(--bg)}
.overFrame .frameSlot>:first-child{outline:1px solid #c1ad82;outline-offset:1px}
@container (max-width:490px){
 .multi{grid-template-columns:135px minmax(0,1fr);gap:7px}
 .frameSlot .drop small{font-size:11px}
 .refSlot .audioRow span{font-size:11px}
 .refSlot .audioRow .tip{display:none}
}
`;
const AUTO="智能识别";
const icons={
    image:'<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="9" cy="9" r="1.5"/><path d="m4 17 5-4 3 2 4-5 5 6"/>',
    audio:'<path d="M9 18V5l11-2v13M9 9l11-2"/><ellipse cx="6" cy="18" rx="3" ry="2.4"/><ellipse cx="17" cy="16" rx="3" ry="2.4"/>',
    add:'<path d="M12 16V3M7 8l5-5 5 5M4 14v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5"/>'
};
const cutsCSS=`
.shotPanel{display:grid;gap:6px;min-width:0}
.shotHead,.shotLine,.shotRefs{display:flex;align-items:center;gap:8px;min-width:0}
.shotHead{padding:0 2px}.shotHead .link{padding:3px 6px;font-size:12px}
.shotHead .link:first-of-type{margin-left:auto}
.shotRows{display:grid;gap:5px;min-width:0;max-height:159px;overflow:auto}
.shotRows .shotEmpty{min-height:92px}.shotLine{padding:5px;background:#16232f;border:1px solid var(--edge);border-radius:6px}
.shotThumb{flex:none;width:78px;height:60px;background:#0d1720;padding:0;overflow:hidden}
.shotThumb img{width:100%;height:100%;object-fit:cover}
.shotThumb:hover img,.shotThumb:focus-visible img{object-fit:contain}
.shotClock{display:grid;flex:none;min-width:120px;gap:1px;line-height:1.3;font-size:12px}
.shotClock small{font-size:11px;white-space:nowrap;font-variant-numeric:tabular-nums}
.shotClock input{margin-left:5px;width:70px;padding:2px 4px}
.shotLine textarea{flex:1;resize:none;min-width:70px;height:60px;padding:6px 8px;border:1px solid #345063;border-radius:5px;color:inherit;background:#101b26;font:inherit}
.shotLine textarea:focus{outline:1px solid #64abbb}
.shotTools{display:grid;grid-template-columns:repeat(3,24px);font-size:12px}
.shotTools button{padding:3px 0}.shotTools .link{grid-column:1/-1}
.shotRefs{overflow-x:auto;align-items:stretch}
.shotRefs .commonAdd{flex:1;min-width:114px;min-height:40px;flex-direction:row;gap:9px}
.shotRefs .commonAdd:not(:only-child){max-width:117px;flex-direction:column;gap:2px}
.shotRefs .card{flex:none;width:121px}
.shotRefs .card .media{height:60px}.shotRefs .card .name{min-height:23px}
.shotRefs .audioRow{height:24px}.shotRefs .audioRow select{max-width:100%}
.shotRefs .commonAdd small{white-space:normal}
.depot.over .shotPanel .drop{border-color:#5a8799}

`;
function glyph(name){
 const el=elem('span','icon');
 el.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round">'+icons[name]+'</svg>';
 return el;
}
const seconds=n=>Number(n).toFixed(2);
const tagRE=/\bref_([0-9]+)(?![\da-z_])/gi;
const clipText=clip=>clip?seconds(clip[0])+'–'+seconds(clip[1])+'s':'';
function selectList(opts,value,fn,label){
 const el=elem('select');el.title=label;el.setAttribute('aria-label',label);
 for(const [k,v] of opts)el.add(new Option(v,k));
 el.value=value;el.onchange=()=>fn(el.value);return el;
}
function mount(node){
 const original=node.comfyClass===ORIGINAL;
 const studio=original||node.comfyClass===STUDIO;
 if(panels.has(node)||!node.addDOMWidget||!['mode','track','assets','prompt'].every(k=>widgets(node,k)))return;
 for(const k of ['mode','track','assets','prompt',...(studio?[]:['text_encoder','vae','audio_decoder'])]){
  const w=widgets(node,k);if(!w)continue;
  w.type='hidden';w.computeSize=()=>[0,-4];
  if(w.inputEl)w.inputEl.style.display='none';
 }
 if(studio)mountStudio(node,()=>panels.get(node)?.());
 const host=elem('div','dapao-tela-media'),root=host.attachShadow({mode:'open'});
 root.append(elem('style','',css+firstFrameCSS+cutsCSS));
 const widget=node.addDOMWidget('tela_media_panel','dapaoTelaMedia',host,{serialize:false,hideOnZoom:false,
  getHeight:()=>PANEL_HEIGHT,getMinHeight:()=>PANEL_HEIGHT,getMaxHeight:()=>PANEL_HEIGHT,
  surfaces:{canvas:'shown',vueNode:'shown',panel:'never'}});
 widget.serialize=false;widget.computeSize=w=>[w,PANEL_HEIGHT];
 const area=elem('main'),top=elem('div','top'),tabs=elem('nav'),depot=elem('section','depot'),
 copy=elem('section','copy'),caption=elem('div','caption'),editor=elem('div','editor'),footer=elem('footer','footer'),
 status=elem('span'),count=elem('span');
 status.setAttribute('role','status');
 // The Goohai drag/drop extension recognizes this marker as node-owned.
 // Otherwise its window capture handler treats a single PNG as an imported workflow.
 host.dataset.ghh3DropSlot="dapao-tela";
 root.append(area);area.append(top,tabs,depot,copy,footer);
 caption.append(elem('strong','','提示词'),count);copy.append(caption,editor);
 editor.contentEditable="true";editor.spellcheck=false;editor.tabIndex=0;editor.setAttribute('role','textbox');
 editor.setAttribute('aria-label','提示词');editor.setAttribute('aria-multiline','true');
 editor.dataset.hint='描述主体、动作、镜头和声音…\n点击参考素材，在光标处插入编号。';
 let key='',pending=false,disposed=false,focusTarget=null,caret=null,ime=false,dialog=null,notice='',bad=false;
 const val=k=>read(node,k),set=(k,v)=>write(node,k,v),linked=k=>node.inputs?.some(p=>p.name===k&&p.link!=null);
 function get(){
  const data=JSON.parse(val('assets')||'{}');
  if(!data||typeof data!=='object'||Array.isArray(data)||data.version&&data.version!==1||data.items&&!Array.isArray(data.items))throw Error("素材清单无法读取，原内容已保留。");
  const a={version:1,first:'',guide:'',items:[],...data};
  a.page=a.page||([MODE[2],MODE[3]].includes(val('mode'))||a.items.length&&val('mode')===AUTO?'refs':'basic');
  return a;
 }
 const active=a=>a.items.filter(r=>r.enabled!==false);
 function plan(a){
  const m=val('mode'),auto=m===AUTO;
  const first=auto?!!a.first||linked('first_override'):[MODE[1],MODE[3]].includes(m);
  const refs=auto?active(a).length>0||linked('extra_refs'):[MODE[2],MODE[3]].includes(m);
  return {first,refs,auto,mode:MODE[Number(first)+2*Number(refs)],items:refs?active(a):[]};
 }
 function signal(text,err=false){notice=text;bad=err;status.textContent=text;status.title=text;status.className=err?'warn':'';}
 const durationMap=new Map();
 const policies=[["keep","保留原参考 · 只预检"],["auto","接近上限时自动缩小参考视频"],["half","参考视频 · 编码面积上限减半"],["quarter","参考视频 · 编码面积上限降到 ¼"]];
 const meter=button("容量预检",capacityDialog,"link","估算当前任务与参考素材，设置视频预处理");
 meter.style.flexShrink="0";meter.dataset.action="capacity";
 function estimate(policy){
   const a=get(),p=plan(a),s=stageValues(),seq=s[0]?.startsWith("分段续拍"),draft=s[0]?.startsWith("①");
   const replay=/^(②|只修接缝|成片二阶)/.test(s[0]||"");
   const f=draft?12.5:Number(val("fps")),ext=linked('extra_refs')&&p.refs;
   const cutMode=a.page==='shots',target=cutMode?shotTimes(a).span:Number(val('seconds')),span=Math.min(target,+s[2]||5);
   const pad=seq&&target>span?Number(s[3]||0):0;
   const t=seq?span:target,tail=Number(f===25);
   const n=draft?Math.min(373,1+4*(cutMode?Math.ceil((t*12.5-1)/4-1e-6):Math.round((t*12.5-1)/4))):Math.ceil(t*f-1e-6)+(target>span&&seq?2*pad+1:0);
   const depth=Math.max(2,1+Math.ceil((n-1-tail)/4));
   const grid=draft&&/^(横版|竖版)/.test(s[1])?1792:val("width")*val("height")/256;
   const goal=depth*grid+Math.ceil((4*(depth-1)+1+tail)*44100/(f*1024));
   let images=0,audio=0,missing=false,vs=[];
   for(const r of p.items){
    if(r.kind==="image"){images++;continue;}
    const m=durationMap.get(r.file),secs=r.clip?r.clip[1]-r.clip[0]:m?.d;
    if(!secs)missing=true;
    const len=Math.min(secs||30,30);
    if(r.kind==="audio"||r.kind==="video"&&r.sound==="original")audio+=Math.ceil(len*44100/1024)+2;
    if(r.kind==="video"){
     if(r.sound==="replace")audio+=1294;
     vs.push({area:m?.pixels?Math.floor(m.pixels/256):1792,deep:1+Math.ceil((Math.round(len*12.5)-1)/4)});
    }
   }
   const local=cutMode?Math.max(0,...a.shots.map(x=>new TextEncoder().encode(x.prompt||'').length+2)):0;
   const text=1024+local+new TextEncoder().encode(val('prompt')||'').length+256*images+512*vs.length;
   const fixed=goal+images*4200+audio+text,max=262143;
   const cost=g=>vs.reduce((total,x)=>total+x.deep*Math.min(x.area,g),0);
   let cap=({half:896,quarter:448})[policy]||1792;
   if(policy==='auto'&&cost(cap)+fixed>max&&vs.length){
    let lo=256,hi=1792;
    while(lo<hi){const m=Math.ceil((lo+hi)/2);if(cost(m)+fixed<=max)lo=m;else hi=m-1;}
    cap=lo;
   }
   const total=fixed+cost(cap),left=max-total;
   const note=replay?"只读取历史任务，不读取当前素材。":
    (seq?"按每段目标时长和余帧估算，实际分镜长度和文字会变。":"")+
    (ext?"外接参考未计入。":"")+(missing?"时长未读到的素材暂按 30 秒估算。":"")+
    (goal>=max?"仅目标已超限，请缩短时长或降低输出尺寸。":left<0?"有超限风险。可缩短参考选段或减少图片。":"文字与媒体按保守值预留，以实际编码为准。");
   return {label:replay?"复用历史":(cutMode?"最长镜头约 ":seq?"单段约 ":"预计 ")+Math.ceil(total*100/max)+"%",warn:!replay&&left<0,
     details:replay?[]:[["单次上限",max],["目标画面和声音",goal],["参考图片估算",images*4200],["参考视频估算",cost(1792)+" → "+cost(cap)],["参考音频估算",audio],["图文编码预留",text],[left<0?"预计超出":"预计剩余",Math.abs(left)]],note,replay};
 }
 function capacityDialog(){
   const a=get(),w=modal("容量预检与素材预处理"),body=elem("div","choice"),desc=elem("small"),ops=elem("div","row buttons");
   const choice=selectList(policies,a.budget||"keep",redraw,"参考视频预处理");
   function redraw(){
    const data=estimate(choice.value);
    body.replaceChildren();
    for(const [k,v]of data.details)body.append(elem("span","",k),elem("b","",v+" 行"));
    desc.textContent=data.note;desc.className=data.warn?'warn':'';
   }
   choice.style.width="100%";
   ops.append(button("取消",()=>w.close()),button("应用预处理设置",()=>{w.close();modify(a=>{a.budget=choice.value;},"已保存参考视频设置",false);},"primary"));
   w.append(choice,body,desc,elem("p","","缩小仅作用于临时参考视频，会损失空间细节。保留原件、选段时长、音轨和输出尺寸。图像按作者固定档位编码，音频按时长计，压缩文件大小不会省行。可点素材设置选段。"),ops);
   redraw();
 }

 function check(){
  const a=get(),p=plan(a),text=val('prompt')||'';
  count.textContent=Array.from(text).length+' 字';
  const code=['T2V','I2V','R2V','I2V + R2V'][MODE.indexOf(p.mode)];
  const guide=val('track')!==TRACK[0],n=p.items.length;
  const cuts=a.page==='shots',title=elem('b','',cuts?'多图切镜 · '+a.shots.length+' 镜':code+' · '+p.mode);
  title.title=cuts?"每张镜头图单独起拍，共用参考不切镜":p.auto?'跟随首帧和启用的参考自动切换':'手动指定，可在设置中恢复智能识别';
  const start=stageValues(),draft=start[0]?.startsWith("①"),refine=start[0]?.startsWith("②"),rejoin=start[0]?.startsWith("只修接缝"),movie=start[0]?.startsWith("成片二阶");
  const wh=draft&&start[1]?.startsWith("横版")?"896×512":draft&&start[1]?.startsWith("竖版")?"512×896":val("width")+"×"+val("height");
  const f=draft?12.5:Number(val('fps')),requested=Math.ceil(f*Number(val('seconds'))-1e-6),baseLen=1+Number(f===25);
  const frames=cuts?requested:draft?Math.min(373,1+4*Math.round((Number(val("seconds"))*12.5-1)/4)):baseLen+4*Math.ceil((requested-baseLen)/4);
  const seq=start[0]?.startsWith("分段续拍");
  const meta=elem('span','',studio?wh+" · "+f+" fps · "+frames+" 帧 · "+seconds(frames/f)+" 秒":movie?"1080P 二阶 · 复用 720P 分段":rejoin?"只修接缝 · 不读当前素材":seq?wh+" · "+f+" fps · "+Math.ceil(Number(val("seconds"))/Number(start[2]||5))+"段 / "+val("seconds")+"秒":refine?'只精修 · 不读新素材':wh+' · '+f+' fps · '+seconds(frames/f)+'s');
  meta.title='预计原生输出 '+frames+' 帧';
  top.replaceChildren(title,meta);
  let info=guide?val('track'):p.items.some(m=>m.kind==='audio'||m.kind==='video'&&m.sound&&m.sound!=='mute')?'参考声音':'生成声音';
  if(!p.auto)info='手动 · '+info;
  if(n)info+=' · '+n+' 份参考';
  if(linked('extra_refs')&&p.refs)info+=' · 外接参考';
  let warning='';
  if(p.first&&!a.first&&!linked('first_override'))warning='缺少首帧';
  if(p.refs&&!n&&!linked('extra_refs'))warning='请添加参考素材';
  if(guide&&!a.guide&&!linked('guide_override'))warning='请添加引导音轨';
  if(!linked('extra_refs'))for(const m of text.matchAll(tagRE))if(+m[1]>n||+m[1]===0)warning=m[0]+' 没有对应的素材';
  for(const type of TYPES)if(p.items.filter(x=>x.kind===type).length>LIMIT[type])warning=NAME[type]+'超过上限 '+LIMIT[type];
  const c=original?{replay:true,label:"",note:""}:estimate(a.budget||"keep");
  meter.hidden=c.replay;if(original)meter.style.display="none";meter.textContent="容量 "+c.label;meter.title=c.note+" 点击设置参考视频预处理。";
  meter.style.color=c.warn?"#ffb16b":"#78d5e4";
  if(cuts){
   warning=shotTimes(a).warning||warning;
   if(!warning&&!text.trim()&&a.shots.some(r=>!r.prompt?.trim()))warning="请写全片提示词，或为每镜写动作";
   if(!warning&&a.shots.some(r=>Array.from((r.prompt||'').matchAll(tagRE)).some(m=>+m[1]>n||+m[1]===0)))warning="请检查镜头里的参考编号";
   info="各镜独立起拍 · "+info;
  }
  const msg=warning||notice||info;
  status.textContent=msg;status.title=msg;status.className=warning||bad?'warn':'';
 }
 function stageValues(){
  if(original)return ["",null];
  if(node.comfyClass===STUDIO)return [Number(val("fps"))===12.5?"①":"",null];
  const i=node.inputs?.findIndex(p=>p.name==="server")??-1;
  let n=null;try{if(i>=0&&node.graph)n=node.getInputNode?.(i);}catch{return [];}
  if(n?.comfyClass==="DapaoTelaMagi2Generate")return [Number(val("fps"))===12.5?"①":"",null];
  return [widgets(n,"phase")?.value,widgets(n,"draft_preset")?.value,widgets(n,"segment_seconds")?.value,widgets(n,"seam_frames")?.value,widgets(n,"prefer_shots")?.value];
 }
 function signature(){return JSON.stringify(stageValues())+JSON.stringify(['mode','track','assets','width','height','seconds','fps','text_encoder','vae','audio_decoder'].map(val).concat(node.inputs?.map(i=>i.link)));}
 function mutate(fn,msg=''){
  if(pending||disposed)return;
  node.graph?.beforeChange?.(node);
  try{
   notice=msg;bad=false;fn();
   node.graph?.change?.();node.setDirtyCanvas(true,true);render();
  }catch(e){signal(e.message,true);}
  finally{node.graph?.afterChange?.(node);}
 }
 function modify(fn,msg='',retag=true){
  mutate(()=>{
   const a=get(),before=plan(a).items,old=val('prompt')||'';
   fn(a);
   if(retag&&before.length){
    const after=plan(a).items;
    const retagText=text=>text.replace(tagRE,(s,i)=>{
     const prev=before[+i-1];if(!prev)return s;
     const k=after.indexOf(prev);
     if(k<0&&original&&prev.kind==="image"&&prev.file===a.first)return "首帧图";
     if(k<0){notice='已移除失效的 '+s+' 标签，请核对提示词。';return '';}
     return 'ref_'+(k+1);
    });
    const updated=retagText(old);
    if(a.page==='shots')for(const shot of a.shots)shot.prompt=retagText(shot.prompt||'');
    if(updated!==old)set('prompt',updated);
   }
   set('assets',JSON.stringify(a));
  },msg);
 }
 function cutPage(next,a){
  const remember=()=>({prompt:val("prompt"),mode:val("mode"),track:val("track")});
  const apply=v=>{
   set("prompt",v.prompt||"");set("mode",v.mode||AUTO);set("track",v.track||TRACK[0]);
   delete v.mode;delete v.prompt;delete v.track;
   set("assets",JSON.stringify(v));caret=null;
  };
  if(next==="shots"){
   const saved=a.cutDraft;delete a.cutDraft;
   const state=saved||{version:1,page:"shots",items:[],shots:[],first:"",guide:""};
   state.back={...a,...remember()};apply(state);
   return;
  }
  const back=a.back||{version:1,page:"basic",items:[],first:"",guide:""};
  delete a.back;
  back.cutDraft={...a,...remember()};apply(back);
 }
 function page(next){
  let a=get();if(a.page===next)return;
  if(next==="shots"||a.page==="shots"){
   mutate(()=>cutPage(next,a));
   a=get();if(a.page===next)return;
  }
  mutate(()=>{
   const cuts=a.cutDraft;delete a.cutDraft;const alt=a.other;delete a.other;
   const snap={...a,prompt:val('prompt'),mode:val('mode'),track:val('track')};
   // Carry plain text to a new page only when it doesn't contain source-bound references.
   const oldText=val('prompt')||'';
   const draft=oldText.match(tagRE)?'':oldText;
   const state=alt?.page===next?{...alt}:{version:1,page:next,items:[],first:'',guide:'',prompt:draft,mode:AUTO,track:TRACK[0]};
   set('prompt',state.prompt||'');set('mode',state.mode||AUTO);set('track',state.track||TRACK[0]);
   delete state.prompt;delete state.mode;delete state.track;
   set('assets',JSON.stringify({...state,other:snap,cutDraft:cuts}));caret=null;
  });
 }
 function selection(){
  const s=root.getSelection?.()||window.getSelection();
  if(!s?.rangeCount)return null;
  const r=s.getRangeAt(0);return editor.contains(r.commonAncestorContainer)?r:null;
 }
 function remember(){const r=selection();if(r)caret=r.cloneRange();}
 function textOf(n){
  if(n.nodeType===3)return n.data;
  if(n.nodeName==='BR')return '\n';
  if(n.dataset?.tag)return n.dataset.tag;
  let t='';
  for(const child of n.childNodes){
   if(child.nodeName==='DIV'&&t&&!t.endsWith('\n'))t+='\n';
   t+=textOf(child);
  }
  return t;
 }
 function sync(){
  if(ime||linked('prompt'))return;
  const value=textOf(editor);
  if(value!==val('prompt')){set('prompt',value);node.graph?.change?.();node.setDirtyCanvas(true,true);}
  remember();check();
 }
 function paintPrompt(a){
  caret=null;editor.replaceChildren();
  editor.contentEditable=linked('prompt')?'false':'true';
  if(linked('prompt')){editor.textContent='已连接外部提示词';return;}
  const txt=String(val('prompt')||''),items=plan(a).items;
  let pos=0;
  for(const m of txt.matchAll(tagRE)){
   if(m.index>pos)editor.append(txt.slice(pos,m.index));
   const el=chip(m[0],items[+m[1]-1]);editor.append(el);pos=m.index+m[0].length;
  }
  if(pos<txt.length)editor.append(txt.slice(pos));
 }
 function chip(tag,rec){
  const el=elem('span','chip'+(rec?'':' missing'));
  el.contentEditable='false';el.dataset.tag=tag;
  if(rec){
   if(rec.kind!=='audio'){
    const pic=elem(rec.kind==='image'?'img':'video');pic.src=view(rec.file);pic.muted=true;pic.preload='metadata';el.append(pic);
   }else el.append('♫ ');
   el.title=base(rec.file);el.onclick=()=>inspect(rec.file,rec.kind,rec.clip);
  }
  el.append(tag);return el;
 }
 let shotEditor=null;
 editor.onfocus=()=>{shotEditor=null;};
 function insert(tag,rec){
  if(rec&&shotEditor?.isConnected&&root.contains(shotEditor)){
   const box=shotEditor;
   box.setRangeText(tag+" ",box.selectionStart,box.selectionEnd,"end");
   box.oninput();box.focus();node.graph?.change?.();
   return;
  }
  if(linked('prompt'))return signal('提示词已外接',true);
  const range=caret&&editor.contains(caret.commonAncestorContainer)?caret:null;
  editor.focus();
  const r=range||document.createRange();
  if(!range){r.selectNodeContents(editor);r.collapse(false);}
  r.deleteContents();
  const frag=document.createDocumentFragment();
  if(rec)frag.append(chip(tag,rec),document.createTextNode(' '));
  else frag.append(document.createTextNode(tag));
  const tail=frag.lastChild;r.insertNode(frag);r.setStartAfter(tail);r.collapse(true);
  const s=root.getSelection?.()||window.getSelection();s.removeAllRanges();s.addRange(r);caret=r.cloneRange();sync();
 }
 editor.oninput=sync;editor.onkeyup=remember;editor.onpointerup=remember;editor.onblur=remember;
 editor.oncompositionstart=()=>ime=true;editor.oncompositionend=()=>{ime=false;sync();};
 editor.onkeydown=e=>{if(!e.isComposing&&!ime&&e.key==='Enter'){e.preventDefault();remember();insert('\n');}};
 editor.addEventListener('paste',e=>{if(e.clipboardData.files.length)return;e.preventDefault();e.stopPropagation();remember();insert(e.clipboardData.getData('text/plain'));});


 function pick(action,kind,index){
  const input=elem('input');input.type='file';input.multiple=action==='add'||action==='shots';
  input.accept=kind?ACCEPT[kind]+(action==='guide'?',video/*':''):Object.values(ACCEPT).join(',');
  input.onchange=()=>upload([...input.files],action,kind,index);input.click();
 }
 // Intercept files before ComfyUI handles them as canvas files. A composed
 // event is retargeted at the shadow host, so inspect its real hit path.
 const bindings=new WeakMap();
 function drag(target,action="add",kind=null,index){
  bindings.set(target,{action,kind,index});
 }
 drag(depot);drag(editor);
 function receive(dt){
  let files=Array.from(dt?.files||[]);
  if(!files.length)files=Array.from(dt?.items||[]).filter(i=>i.kind==="file").map(i=>i.getAsFile()).filter(Boolean);
  return files.map(f=>{
   if(cat(f))return f;
   const ext={"image/png":"png","image/jpeg":"jpg","image/webp":"webp","video/mp4":"mp4","video/webm":"webm","audio/wav":"wav","audio/mpeg":"mp3"}[f.type];
   return ext?new File([f],"clipboard-"+Date.now()+"."+ext,{type:f.type}):f;
  });
 }
 function areaAt(e){
  if(!host.isConnected||disposed||dialog||node.flags?.collapsed)return null;
  const path=e.composedPath?.()||[];
  if(path.includes(host))return path.find(v=>bindings.has(v))||depot;
  const r=host.getBoundingClientRect();
  if(!r.width||e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)return null;
  return root.elementsFromPoint?.(e.clientX,e.clientY).find(v=>bindings.has(v))||depot;
 }
 function attach(files,target){
  if(pending)return signal("素材正在上传，请稍后再试",true);
  if(!files.length)return signal("没有读到文件，请从文件夹拖入或点击选择",true);
  let {action,kind,index}=bindings.get(target)||{action:"add"};
  if(action==="shots"||action==="shotReplace"){
   if(files.some(f=>cat(f)!=="image")||(action==="shotReplace"&&files.length!==1))return signal("镜头只接受图片，替换时请选一张。其他素材放共用参考。",true);
   upload(files,action,kind,index).catch(err=>signal(err.message||"上传失败",true));return;
  }
  if(action==="first"&&target.closest(".frameSlot")&&(files.length!==1||cat(files[0])!=="image")){
   return signal("固定首帧请放一张图片，其他素材放到右侧参考区。",true);
  }
  if(files.length>1||action==="replace"&&kind!==cat(files[0])){action="add";kind=null;index=undefined;}
  upload(files,action,kind,index).catch(err=>signal(err.message||"上传失败",true));
 }
 function captureDrop(e){
  const dt=e.dataTransfer;
  if(!dt||!(dt.files?.length||Array.from(dt.types||[]).includes("Files")||Array.from(dt.items||[]).some(it=>it.kind==="file")))return;
  const target=areaAt(e);
  if(!target){depot.classList.remove("over","overFrame");return;}
  e.preventDefault();e.stopImmediatePropagation();
  if(e.type!=="drop"){
   depot.classList.add("over");
   depot.classList.toggle("overFrame",!!target.closest(".frameSlot"));
   dt.dropEffect="copy";return;
  }
  depot.classList.remove("over","overFrame");
  attach(receive(dt),target);
 }
 function clearDrop(e){if(!e.relatedTarget||!areaAt(e))depot.classList.remove("over","overFrame");}
 function capturePaste(e){
  if(disposed||dialog||!host.isConnected||node.flags?.collapsed)return;
  const path=e.composedPath?.()||[];
  if(!path.includes(host)&&!host.matches(":hover"))return;
  if(!path.includes(host)&&path.some(v=>v?.isContentEditable||["TEXTAREA","INPUT"].includes(v?.tagName)))return;
  const files=receive(e.clipboardData);
  if(!files.length)return;
  const hovered=root.querySelector(".card:hover,.drop:hover,.shotThumb:hover")||root.querySelector(".shotRows:hover,.shotHead:hover");
  e.preventDefault();e.stopImmediatePropagation();
  const slot=hovered||path.find(v=>bindings.has(v));
  attach(files,slot?.matches(".drop,.frameSlot .card,.shotThumb,.shotRows,.shotHead")?slot:depot);
 }
 const listeners={dragenter:captureDrop,dragover:captureDrop,drop:captureDrop,dragleave:clearDrop,dragend:clearDrop,paste:capturePaste};
 for(const [name,handler]of Object.entries(listeners))window.addEventListener(name,handler,true);
 async function upload(files,action='add',kind=null,index){
  if(!files.length||pending)return;
  if(files.length>1&&['first','sound'].includes(action)){action='add';kind=null;}
  if(action!=='add'&&action!=='shots'&&files.length!==1){signal('替换时请选择一个文件',true);return;}
  const incoming=files.map(f=>cat(f));
  if(action==='first'&&incoming[0]!=='image'){action='add';kind=null;}
  if(action==='sound'&&incoming[0]!=='audio'){action='add';kind=null;}
  if(action==='shots'&&get().shots.length+files.length>30)return signal("最多 30 镜，每镜至少 1 秒。",true);
  const a=get(),before=val('assets'),added=[],counts={image:0,video:0,audio:0};
  for(const r of active(a))counts[r.kind]++;
  const errors=[];
  pending=true;area.inert=true;
  try{
   for(const [i,file] of files.entries()){
    const type=incoming[i];
    if(!type||kind&&kind!==type&&!(action==='guide'&&type==='video')){errors.push('不支持 '+file.name);continue;}
    if(action==='add'&&counts[type]>=LIMIT[type]){errors.push(NAME[type]+'达到上限');continue;}
    signal('正在上传 '+(i+1)+' / '+files.length+'   '+file.name);
    const fd=new FormData();
    fd.append('image',file,file.name);fd.append('subfolder','magi2_uploads');fd.append('type','input');
    const r=await api.fetchApi('/upload/image',{method:'POST',body:fd});
    if(!r.ok)throw Error('上传失败 '+r.status+'，请检查文件格式和大小');
    const info=await r.json();
    if(!info.name)throw Error('上传完成但未返回文件名');
    const path=((info.subfolder?info.subfolder+'/':'')+info.name).replace(/\\/g,'/');
    added.push({kind:type,file:path,enabled:true,...(type==='video'?{sound:'original'}:{})});counts[type]++;
   }
  }catch(e){errors.push(e.message);}
  finally{pending=false;area.inert=false;}
  if(disposed)return;
  if(before!==val('assets'))return signal('上传时素材已改变，请重试',true);
  if(added.length)modify(a=>{
   const one=added[0];
   if(action==='shots')a.shots.push(...added.map(m=>({file:m.file,prompt:""})));
   else if(action==='shotReplace')a.shots[index].file=one.file;
   else if(action==='replace'){const m=a.items[index];m.file=one.file;delete m.clip;}
   else if(action==='dub'){const m=a.items[index];m.dub=one.file;m.sound='replace';delete m.dubClip;}
   else if(action==='guide'){a.guide=one.file;delete a.guideClip;if(val('track')===TRACK[0])set('track',TRACK[1]);}
   else if(action==='first')a.first=one.file;
   else{
    if(a.page==='basic'&&added.length===1&&one.kind==='image'&&!a.first)a.first=one.file;
    else{
     const singleAudio=added.length===1&&one.kind==='audio'&&!a.items.length&&!a.guide;
     if(!singleAudio&&a.page==='basic'){
      a.page='refs';
      if(a.other?.page==='refs'){
       // Keep the previous reference draft accessible by switching back.
       const previous={...a.other};delete a.other;
       const draft={...a,page:'basic',mode:val('mode'),track:val('track'),prompt:val('prompt')};
       Object.assign(a,{version:1,items:[],first:'',guide:''},previous,{other:draft});
       set('prompt',previous.prompt||'');set('track',previous.track||TRACK[0]);
       delete a.prompt;delete a.mode;delete a.track;
      }
     }
     a.items.push(...added);
    }
   }
   if(action!=='replace'&&action!=='dub')set('mode',AUTO);
  },'',false);
  if(errors.length)signal(errors.join('，'),true);
 }
 function blank(label,desc,action,kind,style=''){
  const b=elem('button','drop '+style);b.type='button';b.dataset.upload=action;b.dataset.kind=kind||'';
  const row=elem('span','row');row.append(glyph(kind||'add'),elem('b','',label));b.append(row);
  if(desc)b.append(elem('small','',desc));
  b.title='点击上传，或把素材拖到这里';b.onclick=()=>pick(action,kind);
  drag(b,action,kind);return b;
 }
 function dropItem(r,a){
  if(r.role==='first')delete a.first;
  else if(r.role==='guide'){delete a.guide;delete a.guideClip;set('track',TRACK[0]);}
  else a.items.splice(r.i,1);
 }
 function role(rec,newRole){
  modify(a=>{
   const r=rec.role?{file:rec.file,kind:rec.kind,clip:rec.clip,enabled:true}:a.items[rec.i];
   dropItem(rec,a);
   if(newRole==='first'){
    if(a.first)a.items.unshift({file:a.first,kind:'image',enabled:true});
    a.first=r.file;
   }else if(newRole==='ref'){
    if(rec.role==='first')a.page='refs';
    a.items.push(r);
   }else{
    if(a.guide)a.items.push({kind:'audio',file:a.guide,clip:a.guideClip,enabled:true});
    a.guide=r.file;a.guideClip=r.clip;set('track',newRole);
   }
   set('mode',AUTO);
  });
 }
 function remove(rec){
  modify(a=>{dropItem(rec,a);set('mode',AUTO);});
 }
 function tile(rec,label,idx,disabled=false){
  const card=elem('div','card'+(disabled?' disabled':'')),tools=elem('div','tools');
  const audio=rec.kind==='audio',visual=rec.kind==='video',first=rec.role==='first';
  const trim=(dub=false)=>inspect(dub?rec.dub:rec.file,dub?'audio':rec.kind,dub?rec.dubClip:rec.clip,clip=>{
   modify(a=>{
    if(rec.role==='guide')a.guideClip=clip;
    else a.items[rec.i][dub?'dubClip':'clip']=clip;
   });
  },!dub&&!rec.role);
  const options=()=>configure(rec);
  const click=()=>{
   if(disabled)return options();
   if(idx)return insert('ref_'+idx,rec);
   return first?inspect(rec.file,'image'):trim();
  };
  const media=button('',click,'media',idx?'插入 ref_'+idx+' · '+base(rec.file):base(rec.file));
  const len=elem('span','duration',clipText(rec.clip));len.hidden=!rec.clip;
  if(!disabled){
   const thumb=elem(audio?'audio':visual?'video':'img');
   if(visual||audio){
    thumb.preload='metadata';thumb.muted=true;
    thumb.onloadedmetadata=()=>{
     if(Number.isFinite(thumb.duration)&&thumb.isConnected){
       durationMap.set(rec.file,{d:thumb.duration,pixels:thumb.videoWidth*thumb.videoHeight});
       if(!disposed)check();
     }
     if(Number.isFinite(thumb.duration)&&!rec.clip){len.textContent=seconds(thumb.duration)+'s';len.hidden=false;}
     if(visual&&rec.clip)thumb.currentTime=rec.clip[0];
    };
   }
   if(audio){
    const mini=elem('canvas','miniWave');mini.width=260;mini.height=86;media.append(mini);
    const g=mini.getContext('2d');
    g.fillStyle='#53cbe9';g.font='42px sans-serif';g.textAlign='center';g.fillText('♫',130,59);
    thumb.addEventListener('loadedmetadata',async()=>{
     if(!mini.isConnected||thumb.duration>120||!Number.isFinite(thumb.duration))return;
     try{
      const r=await fetch(view(rec.file));
      if(!r.ok||!Number(r.headers.get('content-length'))||Number(r.headers.get('content-length'))>12000000)return;
      const context=new OfflineAudioContext(1,1,8000),audioData=await context.decodeAudioData(await r.arrayBuffer());
      if(!mini.isConnected)return;
      const samples=audioData.getChannelData(0),from=Math.floor((rec.clip?.[0]||0)*8000),to=Math.min(samples.length,Math.ceil((rec.clip?.[1]||thumb.duration)*8000));
      const bars=Array.from({length:65},(_,i)=>{
       const start=Math.floor(from+(to-from)*i/65),end=Math.floor(from+(to-from)*(i+1)/65);
       let peak=0;for(let j=start;j<end;j++)peak=Math.max(peak,Math.abs(samples[j]));return peak;
      }),peak=Math.max(.00001,...bars);
      g.clearRect(0,0,260,86);
      bars.forEach((v,i)=>{const h=2+38*Math.sqrt(v/peak);g.fillRect(i*4,43-h,2,h*2);});
     }catch{}
    });
   }
   thumb.onerror=()=>{len.hidden=false;len.textContent='预览不可用';};
   thumb.src=view(rec.file);media.append(thumb);
  }else media.append(elem('small','','已停用'));
  media.append(elem('span','badge cyan',label),len);
  if(visual)tools.append(button(rec.sound==='mute'?'静':'声',()=>modify(a=>{const m=a.items[rec.i];m.sound=m.sound==='mute'?'original':'mute';}),'',rec.sound==='mute'?'启用视频原声':'静音视频'));
  if(!first)tools.append(button(rec.kind==='image'?'◉':'✂',()=>rec.kind==='image'?inspect(rec.file,'image'):trim(),'',rec.kind==='image'?'预览':'截取与预览'));
  tools.append(button('×',()=>remove(rec),'','从本页移除，不删除源文件'));
  const title=rec.kind==='video'?({mute:'静音',replace:'配音',original:'原声'}[rec.sound]||'静音')+' · ':'';
  const name=button(title+base(rec.file),options,'name','素材设置 · '+base(rec.file));
  card.append(media,tools,name);
  if(rec.kind==='audio'){
   const row=elem('div','audioRow');
   const menu=selectList([['ref','声音参考'],[TRACK[1],'锁定整轨'],[TRACK[2],'前段续声']],rec.role==='guide'?val('track'):'ref',s=>role(rec,s),'声音用途');
   menu.style.maxWidth='100%';menu.style.width='100%';row.append(menu);card.append(row);
  }
  drag(card,rec.role||'replace',rec.kind,rec.i);
  return card;
 }
 function modal(title){
  if(dialog)dialog.close();
  const win=elem('dialog'),row=elem('div','row head');
  row.append(elem('strong','',title),button('×',()=>win.close(),'','关闭'));win.append(row);
  root.append(win);dialog=win;
  win.addEventListener('close',()=>{if(dialog===win)dialog=null;win.querySelectorAll('audio,video').forEach(x=>{x.pause();x.removeAttribute('src');x.load();});win.remove();},{once:true});
  for(const k of ['mousedown','keydown','keyup','wheel','pointerdown','click','dblclick','contextmenu'])win.addEventListener(k,e=>e.stopPropagation());
  win.showModal();return win;
 }
 function configure(rec){
  const w=modal('素材设置 · '+base(rec.file));
  const command=(name,fn,cls='btn')=>button(name,()=>{w.close();fn();},cls);
  const ops=elem('div','row buttons');ops.style.justifyContent='flex-start';
  ops.append(command('替换文件',()=>pick(rec.role||'replace',rec.kind,rec.i)));
  if(rec.kind==='image'){
    if(get().page==='shots'){
     ops.append(command('设为镜头',()=>modify(a=>{dropItem(rec,a);a.shots.push({file:rec.file,prompt:""});})));
    }else ops.append(command(rec.role?'改作参考图':'设为首帧',()=>role(rec,rec.role?'ref':'first')));
    ops.append(command('查看大图',()=>inspect(rec.file,'image')));
  }else ops.append(command('截取与预览',()=>inspect(rec.file,rec.kind,rec.clip,clip=>modify(a=>{if(rec.role)a.guideClip=clip;else a.items[rec.i].clip=clip;}),!rec.role)));
  if(rec.kind==='video'){
   const r=elem('div','row box');r.append(elem('span','','参考声音'));
   const menu=selectList([['mute','静音'],['original','视频原声'],['replace','替换配音']],rec.sound||'mute',v=>{
    w.close();if(v==='replace'&&!rec.dub)pick('dub','audio',rec.i);else modify(a=>a.items[rec.i].sound=v);
   },'视频声音');
   r.append(menu,command('选择配音',()=>pick('dub','audio',rec.i)));
   if(rec.dub)r.append(command('截取配音',()=>inspect(rec.dub,'audio',rec.dubClip,clip=>modify(a=>a.items[rec.i].dubClip=clip),false)));
   w.append(r);
  }
  if(!rec.role){
   const pos=rec.i,move=d=>modify(a=>{const m=a.items.splice(pos,1)[0];a.items.splice(pos+d,0,m);});
   if(pos>0)ops.append(command('左移',()=>move(-1)));
   if(pos+1<get().items.length)ops.append(command('右移',()=>move(1)));
   ops.append(command(rec.enabled===false?'启用':'停用',()=>modify(a=>a.items[pos].enabled=rec.enabled===false)));
  }
  ops.append(command('移除',()=>remove(rec),'danger'));w.append(ops);
 }


 function inspect(file,kind,span,apply,reference=true){
  const w=modal((apply?'截取 · ':'预览 · ')+base(file));
  const url=view(file),image=kind==='image',player=elem(image?'img':kind,'preview');w.append(player);
  if(image){player.src=url;return;}
  player.controls=true;player.preload='metadata';
  if(!apply){player.src=url;return;}
  const canvas=elem('canvas','strip');canvas.width=1200;canvas.height=200;
  canvas.setAttribute('aria-label','移动左右端点截取，点击轨道定位');canvas.title='拖动端点选取范围，点击轨道定位';
  const marks=elem('div','marks'),times=elem('div','times'),row=elem('div','row buttons'),err=elem('div','msg warn'),amount=elem('b','link');
  const num=(name)=>{
   const input=elem('input');input.type='number';input.min='0';input.step='0.01';input.setAttribute('aria-label',name);times.append(elem('span','',name),input);return input;
  };
  const start=num('开始'),end=num('结束');times.append(elem('span','','秒'),amount);
  let dur=0,a=0,b=0,pickEnd='',looping=false,paint=null;
  const min=reference?2:.05;
  const frame=elem('canvas');frame.width=canvas.width;frame.height=canvas.height;
  const ctx=canvas.getContext('2d'),gfx=frame.getContext('2d');
  const draw=()=>{
   if(!dur||!w.open)return;
   const x=1200*a/dur,y=1200*b/dur;
   ctx.clearRect(0,0,1200,200);ctx.drawImage(frame,0,0);
   ctx.fillStyle='#05121bd9';ctx.fillRect(0,0,x,200);ctx.fillRect(y,0,1200-y,200);
   ctx.fillStyle='#1ac1e91d';ctx.fillRect(x,0,y-x,200);ctx.strokeStyle='#55def8';ctx.lineWidth=4;ctx.strokeRect(x,2,y-x,196);
   for(const z of [x,y]){
    const i=Math.max(0,Math.min(1180,z-10));ctx.fillStyle='#35bfe9';ctx.fillRect(i,0,20,200);
    ctx.fillStyle='#0d3143';ctx.fillRect(i+8,73,4,54);
   }
   ctx.fillStyle='#fff';ctx.fillRect(Math.round(player.currentTime/dur*1197),0,3,200);
  };
  function update(fields=true){
   if(fields){start.value=a.toFixed(3);end.value=b.toFixed(3);}
   amount.textContent='已选 '+seconds(b-a)+' 秒';
   const ok=dur&&Number.isFinite(a)&&Number.isFinite(b)&&a>=0&&b<=dur+.001&&b-a>=min-1e-6&&b-a<=30.001;
   err.textContent=ok?'':'请选取 '+min+' 至 30 秒的有效片段';
   save.disabled=!ok;play.disabled=!ok;draw();
  }
  function halt(){looping=false;player.pause();cancelAnimationFrame(paint);play.textContent='试听 / 预览选段';}
  function tick(){
   if(!w.open)return;
   if(looping&&player.currentTime>=b-.008){halt();player.currentTime=b;}
   draw();if(!player.paused)paint=requestAnimationFrame(tick);
  }
  const play=button('试听 / 预览选段',async()=>{
   if(!player.paused){halt();return;}
   player.currentTime=a;looping=true;
   try{await player.play();play.textContent='停止';}catch{err.textContent='当前文件无法在浏览器播放。';}
  },'btn');
  const save=button('应用选段',()=>{
   if(save.disabled)return;
   halt();w.close();apply(a===0&&b>=dur-.001?null:[+a.toFixed(3),+b.toFixed(3)]);
  },'primary');
  row.append(button('恢复整段',()=>{halt();a=0;b=dur;player.currentTime=0;update();},'btn'),play,button('取消',()=>w.close()),save);
  w.append(canvas,marks,times,elem('small','','拖动蓝色端点或输入秒数。改动只用于本次素材，不会修改原文件。'),err,row);
  play.disabled=save.disabled=true;
  player.onplay=()=>{cancelAnimationFrame(paint);tick();};
  player.onpause=()=>{play.textContent='试听 / 预览选段';looping=false;draw();};
  player.onseeked=draw;
  w.addEventListener('close',()=>cancelAnimationFrame(paint),{once:true});
  function grab(e){
   const box=canvas.getBoundingClientRect();return Math.max(0,Math.min(1,(e.clientX-box.left)/box.width))*dur;
  }
  function move(e){
   if(!pickEnd)return;
   const t=grab(e);
   if(pickEnd==='a')a=Math.max(0,Math.min(t,b-min));
   if(pickEnd==='b')b=Math.min(dur,Math.max(t,a+min));
   player.currentTime=pickEnd==='b'?Math.max(a,b-.03):a;update();
  }
  canvas.onpointerdown=e=>{
   if(!dur)return;e.preventDefault();halt();const t=grab(e);
   const dist=Math.min(Math.abs(a-t),Math.abs(b-t));
   if(dist*canvas.getBoundingClientRect().width/dur>22){player.currentTime=t;draw();return;}
   pickEnd=Math.abs(t-a)<Math.abs(t-b)?'a':'b';canvas.setPointerCapture(e.pointerId);move(e);
  };
  canvas.onpointermove=move;
  canvas.onpointerup=canvas.onpointercancel=()=>{pickEnd='';};
  for(const input of [start,end])input.oninput=()=>{
   halt();a=start.valueAsNumber;b=end.valueAsNumber;
   if(!Number.isFinite(a)||!Number.isFinite(b)){save.disabled=play.disabled=true;return;}
   player.currentTime=Math.max(0,Math.min(dur,input===start?a:b-.03));update(false);
  };
  async function wave(){
   if(dur>3600)return;
   const res=await fetch(url);
   if(!res.ok||Number(res.headers.get('content-length'))>67108864)return;
   const buf=await res.arrayBuffer();if(!w.open||buf.byteLength>67108864)return;
   const context=new OfflineAudioContext(1,1,16000);
   const decoded=await context.decodeAudioData(buf);if(!w.open)return;
   const data=decoded.getChannelData(0),step=Math.max(1,Math.floor(data.length/400)),peaks=[];
   let max=.001;
   for(let i=0;i<400;i++){
    let peak=0;
    for(let j=i*step;j<Math.min((i+1)*step,data.length);j++)peak=Math.max(peak,Math.abs(data[j]));
    peaks.push(peak);max=Math.max(max,peak);
   }
   gfx.fillStyle='#6bd2f2';peaks.forEach((p,i)=>{const h=1+92*Math.sqrt(p/max);gfx.fillRect(i*3,100-h,2,h*2);});draw();
  }
  async function strip(){
   const v=elem('video');v.preload='auto';v.muted=true;v.src=url;
   w.addEventListener('close',()=>{v.removeAttribute('src');v.load();},{once:true});
   await new Promise((ok,fail)=>{v.onloadeddata=ok;v.onerror=fail;});
   for(let i=0;i<9&&w.open;i++){
    await new Promise((ok,fail)=>{v.onseeked=ok;v.onerror=fail;v.currentTime=(i+.5)*dur/9;});
    if(!w.open)return;
    const ww=v.videoWidth,hh=v.videoHeight,ratio=1200/9/200,sw=Math.min(ww,hh*ratio),sh=Math.min(hh,ww/ratio);
    gfx.drawImage(v,(ww-sw)/2,(hh-sh)/2,sw,sh,i*1200/9,0,1200/9,200);draw();
   }
  }
  player.onerror=()=>{if(w.open)err.textContent='浏览器无法解码此文件，请换用 MP4、WAV 或 MP3。';};
  player.onloadedmetadata=()=>{
   if(!Number.isFinite(player.duration)||player.duration<=0)return;
   dur=player.duration;a=span?.[0]||0;b=Math.min(span?.[1]||dur,dur);
   start.max=end.max=dur;marks.replaceChildren(...Array.from({length:5},(_,i)=>elem('span','',seconds(dur*i/4)+'s')));
   player.currentTime=a;update();(kind==='audio'?wave():strip()).catch(()=>{if(w.open)draw();});
  };player.src=url;
 }
 function settings(){
  const w=modal('高级设置');
  const form=elem('div','choice');
  const modes=[[AUTO,AUTO],...MODE.map(t=>[t,t])];
  const mode=selectList(modes,val('mode'),()=>{},'手动指定模式');
  if(get().page!=='shots')form.append(elem('span','','生成模式'),mode);
  const models={};
  if(!studio)for(const [key,label] of [['text_encoder','参考编码器'],['vae','图像 VAE'],['audio_decoder','音频 VAE']]){
   const input=elem('input');input.value=val(key);input.disabled=linked(key);models[key]=input;form.append(elem('span','',label),input);
  }
  const extra=[];
  if(original){
   const opts=[
     ["sampler_name","采样器"],["scheduler","调度器"],["speed_mode","采样速度"],
     ["attention_backend","关闭 Spark 时的注意力"],["video_shift","视频偏移",.5,15,.5],
     ["audio_shift","声音偏移",.5,15,.5],["top_k","每次选用专家数",1,8,1],
     ["skip_layers","LoRA 跳过层"],["tile_size","解码分块（−1 自动）",-1,2048,1],
     ["save_resume_checkpoint","保存恢复点"],["ram_gb","内存上限 GB（0 自动）",0,512,.5],
     ["vram_cache_gb","手动显存缓存 GB",0,512,.5],["experts_per_batch","每批专家数",8,256,1],
     ["token_chunk","分块长度",256,4096,1],["prefetch","预读取"],["fast_grouped_mm","快速矩阵计算"],
     ["direct_io","直接读取磁盘"],["progressive_experts_dir","分层专家目录"],["progressive_bpw","分层专家精度"]
   ];
   form.style.gridTemplateColumns="minmax(185px,auto) minmax(0,1fr)";
   form.style.maxHeight="min(500px,58vh)";form.style.overflowY="auto";form.style.paddingRight="8px";
   for(const [key,label,min,max,step] of opts){
    const widget=widgets(node,key);
    if(!widget)continue;
    const cur=val(key), choices=widget.options?.values;
    const input=typeof cur==="boolean"?selectList([["true","开启"],["false","关闭"]],String(cur),()=>{},label):
      Array.isArray(choices)?selectList(choices.map(x=>[x,x]),cur,()=>{},label):elem("input");
    if(input.tagName==="INPUT"){
     if(typeof cur==="number"){input.type="number";input.min=min;input.max=max;input.step=step;input.required=true;}
     input.value=cur;
    }
    input.setAttribute("aria-label",label);
    input.disabled=linked(key)||(key==="attention_backend"&&val("spark_enabled"))||
      (key==="skip_layers"&&!val("use_lora"))||(key==="vram_cache_gb"&&val("vram_mode")!=="Manual");
    extra.push([key,input]);form.append(elem("span","",label),input);
   }
  }
  if(node.comfyClass===STUDIO){
   for(const [key,label] of [["sampler","采样器"],["shift","时间偏移"],["knots","采样节点"],["spark_warmup","Spark 预热"],["step_cache","采样缓存"],["ref_tokens","参考编码"],["ref_cache","参考缓存"],["latent_upscaler","潜空间放大模型"],["controlnet","ControlNet"],["extra_options","其他 TELA 参数"]]){
    const widget=widgets(node,key);
    if(!widget||Number(val("fps"))===12.5&&!["sampler","shift"].includes(key))continue;
    let choices=widget.options?.values;
    if(key==="sampler"&&Number(val("fps"))===12.5)choices=["","euler"];
    const input=Array.isArray(choices)?selectList(choices.map(x=>[x,x||"默认"]),val(key),()=>{},label):elem('input');
    if(!Array.isArray(choices))input.value=val(key);
    if(key==="spark_warmup"){input.type="number";input.min="-1";input.max="1";input.step="0.05";}
    input.disabled=linked(key);extra.push([key,input]);form.append(elem("span","",label),input);
   }
  }
  const r=elem('div','row buttons');
  r.append(button('取消',()=>w.close()),button('保存',()=>{
   if(extra.some(([,v])=>!v.checkValidity()))return;
   w.close();mutate(()=>{for(const [key,input]of extra)if(!input.disabled)set(key,(original&&typeof val(key)==="boolean")?input.value==="true":(key==="spark_warmup"||original&&typeof val(key)==="number")?Number(input.value):input.value);set('mode',mode.value);for(const [k,v] of Object.entries(models))if(!v.disabled)set(k,v.value.trim()||'auto');});
  },'primary'));
  w.append(form,elem('small','','默认根据素材识别生成方式。留空表示使用默认值。'),r);
 }
 function shotTimes(a){
  const rows=a.shots||[],fps=Number(val('fps')),sec=Number(val('seconds'));
  const n=rows.length,total=Math.ceil(fps*sec-1e-6),points=[0];
  let last=0,warning="";
  if(n<2)warning='请添加至少两张镜头图';
  for(let i=1;i<=n;i++){
   if(i<n&&rows[i].at==null)continue;
   const next=i===n?total:Math.round(Number(rows[i].at)*fps);
   for(let j=last+1;j<=i;j++){
    points[j]=points[last]+Math.round((next-points[last])*(j-last)/(i-last));
    if(!Number.isFinite(points[j])||points[j]-points[j-1]<Math.ceil(fps))warning="按顺序填切入秒，每镜至少 1 秒";
   }
   last=i;
  }
  const spans=rows.map((_,i)=>points[i+1]-points[i]);
  const range=i=>seconds(points[i]/fps)+" – "+seconds(points[i+1]/fps)+" 秒";
  return {warning,range,span:n&&!warning?Math.max(...spans)/fps:sec,total};
 }
 function shotsPanel(a,make,guide){
  const wrap=elem('div','shotPanel'),head=elem('div','shotHead'),rows=elem('div','shotRows');
  const list=a.shots||[],t=shotTimes(a);
  const last=a.back?.page==='refs'?a.back:a.back?.other?.page==='refs'?a.back.other:null;
  const pickShots=()=>pick('shots','image');
  head.append(elem('b','','镜头图'),elem('small','','每图开一镜 · 切入秒留空均分'));
  if(!list.length&&!a.items.length&&!a.guide&&(last?.first||last?.items?.length)){
   head.append(button('沿用全能参考素材',()=>modify(data=>{
    data.items=JSON.parse(JSON.stringify(last.items||[]));
    if(last.first)data.shots=[{file:last.first,prompt:""}];
    if(last.guide){data.guide=last.guide;data.guideClip=last.guideClip;set('track',last.track||TRACK[1]);}
   },'已带入素材，点参考图文件名可改为镜头图。'),'link','带入原首帧和参考素材，参考素材会放在共用参考区。'));
  }
  const add=button('＋ 添加镜头',pickShots,'link','点击、拖入或粘贴镜头图，支持多选');
  drag(add,'shots','image');drag(head,'shots','image');drag(rows,'shots','image');
  head.append(add);wrap.append(head);
  const storeText=(i,patch)=>{
   const v=get();if(v.page!=='shots'||v.shots?.[i]?.file!==list[i].file)return;
   Object.assign(v.shots[i],patch);
   set('assets',JSON.stringify(v));key=signature();check();
   node.setDirtyCanvas(true,true);
  };
  list.forEach((row,i)=>{
   const rowEl=elem('div','shotLine'),pic=button('',()=>pick('shotReplace','image',i),'shotThumb','替换镜头 '+(i+1)+' · '+base(row.file));
   const img=elem('img');img.alt='镜头 '+(i+1);img.src=view(row.file);pic.append(img);
   drag(pic,'shotReplace','image',i);
   img.onerror=()=>{pic.title="找不到镜头图片，点击重新选择";img.alt="重新选图";};
   const details=elem('div','shotClock'),time=elem('small','range',t.range(i));
   details.append(elem('b','','镜头 '+(i+1)),time);
   if(i){
    const field=elem('input');field.type='number';field.step='0.01';field.min=0;field.max=Number(val('seconds'));field.placeholder='均分';field.value=row.at??"";
    field.setAttribute('aria-label','镜头 '+(i+1)+' 切入秒');
    field.oninput=()=>{
     const num=field.value===""?null:field.valueAsNumber;
     if(num!==null&&!Number.isFinite(num))return;
     storeText(i,{at:num});
     const now=shotTimes(get());
     rows.querySelectorAll(".range").forEach((e,j)=>{e.textContent=now.range(j);});
    };
    field.onchange=()=>node.graph?.change?.();
    const line=elem('label','','切入秒');line.append(field);details.append(line);
   }else details.append(elem('small','','从 0 秒开始'));
   const text=elem('textarea');text.value=row.prompt||"";
   text.setAttribute('aria-label','镜头 '+(i+1)+' 动作和对白');
   text.placeholder='本镜动作、运镜和对白，可留空';
   text.onfocus=()=>{shotEditor=text;};
   text.oninput=()=>storeText(i,{prompt:text.value});
   text.onchange=()=>node.graph?.change?.();
   const tools=elem('div','shotTools');
   const move=d=>modify(v=>{
    const other=v.shots[i+d],current=v.shots[i];
    v.shots[i]={...other,at:current.at};
    v.shots[i+d]={...current,at:other.at};
   });
   const up=button("↑",()=>move(-1),'','上移镜头'),down=button("↓",()=>move(1),'','下移镜头');
   up.disabled=!i;down.disabled=i===list.length-1;
   const removeShot=v=>{v.shots.splice(i,1);if(!i&&v.shots.length)delete v.shots[0].at;};
   tools.append(up,down,button('×',()=>modify(removeShot),'','移除镜头'),
    button('作参考',()=>modify(v=>{removeShot(v);v.items.push({kind:"image",file:row.file,enabled:true});}),'link','改作共用参考，不再单独起拍'));
   rowEl.append(pic,details,text,tools);rows.append(rowEl);
  });
  if(!list.length)rows.append(blank('添加镜头图','按镜头顺序选图，也可以拖入或粘贴','shots','image','shotEmpty'));
  wrap.append(rows);
  const refs=elem('div','shotRefs');
  const common=blank('共用参考',a.items.length||guide?'点击或拖入':'四视图、场景、视频或声音放这里，不会另起镜头','add',null,'commonAdd');
  refs.append(common);
  a.items.forEach((m,i)=>refs.append(make(m,i)));
  if(guide)refs.append(guide);
  wrap.append(refs);
  return wrap;
 }

 function frameSlot(a,first,enabled){
  const slot=elem('div','frameSlot');
  slot.append(first||blank('固定首帧','点击或拖入开场图','first','image'));
  const previous=a.other?.page==='basic'&&a.other.first;
  const hint=()=>elem('small','frameHint','留空不固定开场');
  if(first){
   if(!enabled)first.querySelector('.badge').textContent='首帧未启用';
   slot.append(button('移除首帧',()=>remove({role:'first'}),'frameHint','移除首帧，保留右侧参考素材'));
  }else if(previous){
   // Reuse only by explicit choice. Never silently change the saved task or double-count a reference.
   const reuse=button('沿用首帧页图片',()=>{
    const i=a.items.findIndex(r=>r.kind==='image'&&r.file===previous);
    if(i>=0)role({i,kind:'image',file:previous},'first');
    else modify(data=>{data.first=previous;set('mode',AUTO);});
   },'frameHint','使用「首帧 / 文生视频」页的 '+base(previous));
   const preview=elem('img');preview.alt='';
   preview.onerror=()=>reuse.replaceWith(hint());
   preview.src=view(previous);reuse.prepend(preview);slot.append(reuse);
  }else slot.append(hint());
  return slot;
 }
 function render(){
  if(disposed||pending)return;
  shotEditor=null;
  const a=get(),basic=a.page==='basic',p=plan(a),was=depot.querySelector('.shelf')?.scrollTop||0;
  key=signature();
  tabs.replaceChildren();
  const cuts=a.page==='shots',pages=[['basic','首帧 / 文生视频'],['refs','全能参考']];
  if(node.comfyClass===STUDIO)pages.push(['shots','多图切镜']);
  caption.querySelector('strong').textContent=cuts?'全片提示词 · 各镜共用':'提示词';
  editor.dataset.hint=cuts?'写各镜共同的人物、风格和声音。动作与对白填在各镜旁边。':'描述主体、动作、镜头和声音…\n点击参考素材，在光标处插入编号。';
  const scroll=depot.querySelector('.shotRows')?.scrollTop||0;
  const beforeRows=depot.querySelectorAll('.shotLine').length;
  for(const [id,title] of pages){
   const b=button(title,()=>page(id),id===a.page?'on':'');
   b.setAttribute('aria-pressed',String(id===a.page));tabs.append(b);
  }
  const first=a.first?tile({file:a.first,kind:'image',role:'first'},'首帧',0,!p.first):null;
  const guide=a.guide?tile({file:a.guide,kind:'audio',role:'guide',clip:a.guideClip},'引导音轨',0,val('track')===TRACK[0]):null;
  const make=(m,i)=>{
   const idx=p.items.indexOf(m)+1;
   return tile({...m,i},idx?'ref_'+idx:'未启用',idx,!idx);
  };
  const children=[];
  if(cuts)children.push(shotsPanel(a,make,guide));
  else if(basic&&a.items.length<=1&&a.items.every(m=>m.kind==='audio')&&!(guide&&a.items.length)){
   const both=elem('div','duo');
   both.append(first||blank('首帧','留空可直接文生','first','image'),
       guide||(a.items.length?make(a.items[0],0):blank('参考音频','可选 · 拖入或点击','sound','audio')));
   children.push(both);
  }else{
   const multi=elem('div','multi'),refs=elem('div','refSlot'),shelf=elem('div','shelf');
   if(original){
    multi.style.gridTemplateColumns="minmax(0,1fr)";
    multi.append(refs);
    if(first)shelf.append(first);
   }else multi.append(frameSlot(a,first,p.first),refs);
   a.items.forEach((m,i)=>shelf.append(make(m,i)));
   if(guide)shelf.append(guide);
   const any=shelf.childElementCount>0;
   const add=blank(any?'添加参考':'添加参考素材',any?'拖放或点击':original?'拖入图片、视频或音频，按顺序编号。点击素材插入编号。':node.comfyClass===STUDIO?'图片、视频、音频放这里。逐图开场请选「多图切镜」':'图片、视频、音频放这里，首帧请放左侧','add',null,any?'mini':'wide');
   if(any){shelf.append(add);refs.append(shelf);}
   else refs.append(add);
   const count=elem('div','audioRow');
   count.append(elem('span','',TYPES.map((k,i)=>['图片','视频','音频'][i]+' '+p.items.filter(m=>m.kind===k).length+'/'+LIMIT[k]).join('   ·   ')));
   if(!original&&!first&&a.items.some(m=>m.kind==='image'))count.append(elem('span','tip','点图片名可设为首帧'));
   refs.append(count);
   children.push(multi);
  }
  depot.replaceChildren(...children);
  const shotRows=depot.querySelector('.shotRows');if(shotRows)shotRows.scrollTop=beforeRows&&beforeRows<a.shots.length?shotRows.scrollHeight:scroll;
  const shelf=depot.querySelector('.shelf');if(shelf)shelf.scrollTop=was;
  footer.replaceChildren(status,meter,button('高级设置',settings,'link'));
  paintPrompt(a);check();
 }
 function refresh(){
  if(disposed||pending)return;
  try{
   if(signature()!==key){render();return;}
   if(root.activeElement!==editor&&!linked('prompt')&&textOf(editor)!==(val('prompt')||''))paintPrompt(get());
  }catch(e){signal(e.message,true);}
 }
 const timer=setInterval(()=>{if(host.isConnected)refresh();},550);
 const removed=node.onRemoved;
 node.onRemoved=function(...args){
  dialog?.close();disposed=true;clearInterval(timer);panels.delete(node);for(const [name,handler]of Object.entries(listeners))window.removeEventListener(name,handler,true);
  return removed?.apply(this,args);
 };
 for(const k of ['mousedown','pointerdown','dblclick','wheel','keydown','keyup','contextmenu','paste','copy','cut'])host.addEventListener(k,e=>e.stopPropagation());
 panels.set(node,refresh);requestAnimationFrame(refresh);
}
function refreshNode(n){if(!supports(n))return;mount(n);panels.get(n)?.();}
app.registerExtension({
 name:'dapao.tela.magi2.media',
 nodeCreated:refreshNode,
 loadedGraphNode(n){if(supports(n))requestAnimationFrame(()=>refreshNode(n));},
 afterConfigureGraph(){for(const n of app.graph?._nodes||[])if(supports(n))refreshNode(n);}
});
