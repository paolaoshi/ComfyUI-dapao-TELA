import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

// This module touches only the media controls of DapaoTelaMagi2Media.
const NODE = "DapaoTelaMagi2Media";
const PANEL_HEIGHT = 430;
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
const css = `
:host{font:13px/1.35 "Microsoft YaHei UI",sans-serif;color:#e1eeed;background:#101d23;box-sizing:border-box;min-height:0;overflow:auto;border:1px solid #376461;border-radius:10px;scrollbar-width:thin;display:block;height:100%;overscroll-behavior:contain;color-scheme:dark}
*{box-sizing:border-box} [hidden]{display:none!important} main{padding:8px;display:grid;gap:7px;min-width:500px}
button,select{font:inherit;color:inherit;cursor:pointer;border:1px solid #36525d;border-radius:7px;background:#20333e;padding:4px 7px;white-space:nowrap}
button:hover,select:hover{border-color:#78ddcc;background:#284550}
button:focus-visible,select:focus-visible{outline:2px solid #f6c675}
button:disabled{cursor:default;opacity:.45}
small{color:#a6bdc5;font-size:12px}strong{font-weight:650}em{font-style:normal;color:#86dfce}
.spread,.row,.actions{display:flex;align-items:center;gap:6px;min-width:0}.spread{justify-content:space-between}.wrap{flex-wrap:wrap}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;min-width:0}
.pill{font-size:12px;color:#7adccc;border:1px solid #38675f;background:#163833;border-radius:14px;padding:3px 10px}
nav{display:flex;gap:6px}nav button{flex:1;font-weight:550;padding:5px 4px}
button.on,.primary{color:#0b302d;background:#83e0c9;font-weight:700;border-color:#83e0c9}
button.on:hover,.primary:hover{background:#a0ebd8}
.group{background:#172932;border:1px solid #304850;border-radius:9px;padding:7px;min-width:0;display:grid;gap:6px}
.group.used{border-color:#438e7d;background:#162f32}
.slot{display:flex;align-items:center;gap:8px;min-height:41px;overflow:hidden}
.cover{width:62px;height:40px;display:grid;place-items:center;flex-shrink:0;padding:0;overflow:hidden;background:#0b151a;color:#91d7cb;font-weight:bold}
.cover img,.cover video{object-fit:contain;width:100%;height:38px}
.file{flex:1;min-width:0}.file span,.file b{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.file b{font-size:13px}
.file span{font-size:12px;color:#a5bbc4}
.slot button:not(.cover),.actions button,.nav button,select{font-size:12px;padding:4px 7px}
.tray{border:1px dashed #547b80;padding:5px 7px;border-radius:8px;text-align:center;color:#9cccc9;background:#14272e}
.over{background:#245448!important;border-color:#9ff9d6!important}
.refs{display:grid;gap:6px;max-height:156px;overflow-y:auto;overscroll-behavior:contain;scrollbar-width:thin}
.item{display:grid;gap:7px;align-items:center;background:#0f2028;border:1px solid #2c424d;border-radius:8px;padding:4px 6px;grid-template-columns:22px 62px minmax(90px,1fr) auto}
.item.active{border-left:3px solid #74d4bf}
.item input{width:18px;height:18px;accent-color:#56c8ae;cursor:pointer;margin:0}
.tag{font-size:12px;color:#91e4cd;background:#153a34;border-color:#2d5d58;padding:2px 7px;font-family:Consolas,monospace}
.tag.off{border:0;color:#a0b3ba;background:transparent;padding:1px}
.item .actions{justify-content:end;gap:4px;flex-wrap:wrap;max-width:300px}
.status{color:#a6cfc3;line-height:1.5;font-size:13px;white-space:pre-line}
.warn{color:#ffd399}.fail{color:#ffb2a1}
.foot{padding:4px 6px;background:#13252c;border-radius:6px;display:grid;gap:6px}
.nav button{flex:auto}.link{color:#8fdbcd}
select{background:#11212a;max-width:230px}
dialog{max-width:85vw;max-height:86vh;border:1px solid #54988b;border-radius:12px;background:#102028;color:white;padding:18px;}
dialog::backdrop{background:#000a}dialog img,dialog video{object-fit:contain;max-width:78vw;max-height:70vh;display:block;margin-top:12px}dialog audio{width:450px;max-width:78vw;margin-top:14px}
`;
function mount(node){
 if (panels.has(node) || !node.addDOMWidget || !["mode","track","assets"].every(k=>widgets(node,k))) return;
 // Preserve the three original serialized widgets. No additional saved value for the DOM panel.
 for (const k of ["mode","track","assets"]){
    const w=widgets(node,k);
    w.type="hidden";
    w.computeSize=()=>[0,-4];
    if(w.inputEl)w.inputEl.style.display="none";
 }
 const host=elem("div","dapao-tela-media");
 const root=host.attachShadow({mode:"open"});
 root.append(elem("style","",css));
 const widget=node.addDOMWidget("tela_media_panel","dapaoTelaMedia",host,{
    serialize:false,hideOnZoom:false,getMinHeight:()=>PANEL_HEIGHT,getHeight:()=>PANEL_HEIGHT,
    getMaxHeight:()=>PANEL_HEIGHT,surfaces:{canvas:"shown",vueNode:"shown",panel:"never"}
 });
 widget.serialize=false;
 widget.computeSize=w=>[w,PANEL_HEIGHT];
 const area=elem("main");root.append(area);
 let last="",ticket=0,notice="",warn="",busy=false,disposed=false;
 const durations=new Map();
 const isFirst=()=>[1,3].includes(MODE.indexOf(read(node,"mode")));
 const isRef=()=>[2,3].includes(MODE.indexOf(read(node,"mode")));
 function data(){
    const raw=String(read(node,"assets")||"").trim();const a=JSON.parse(raw||"{}");
    if(!a || typeof a!=="object"||Array.isArray(a)||(a.version??1)!==1||(a.items!==undefined&&!Array.isArray(a.items)))throw Error("素材记录格式不兼容。请重新载入画布。");
    return {version:1,first:"",guide:"",items:[],...a};
 }
 function change(fn,msg=""){
    if(busy)return;
    node.graph?.beforeChange?.(node);
    try{notice=msg;warn="";fn();node.graph?.change?.();}
    catch(e){warn=e.message;}
    finally{node.graph?.afterChange?.(node);node.setDirtyCanvas(true,true);render();}
 }
 function update(fn,msg=""){
    change(()=>{const a=data();fn(a);write(node,"assets",JSON.stringify(a));},msg);
 }
 function preview(file,kind){
    const pop=elem("dialog"),head=elem("div","spread");
    const im=elem(kind==="image"?"img":kind);
    head.append(elem("strong","",base(file)),button("关闭",()=>pop.close()));
    im.src=view(file);if(kind!=="image"){im.controls=true;im.preload="metadata";}
    im.onerror=()=>{head.firstChild.textContent="素材无法预览，请检查 input 文件或重新上传。";};
    pop.append(head,im);root.append(pop);
    pop.onclose=()=>{im.pause?.();im.removeAttribute("src");pop.remove();};pop.showModal();
 }
 function cover(file,kind,active){
    const b=button(file?(kind==="audio"?"▶ 试听":"预览"):"＋",()=>file&&preview(file,kind),"cover","预览 "+base(file));
    if(!file){b.disabled=true;return b;}
    if(!active){b.textContent="预览";return b;}
    const media=elem(kind==="image"?"img":kind);
    if(kind!=="image"){
       media.preload="metadata";media.muted=true;
       media.onloadedmetadata=()=>{if(!disposed&&media.isConnected&&Number.isFinite(media.duration)){durations.set(file,media.duration);summary();}};
    }
    media.onerror=()=>{b.textContent="检查文件";b.classList.add("warn");};
    media.src=view(file);
    if(kind!=="audio")b.textContent="";else media.hidden=true;
    b.append(media);
    return b;
 }
 function slot(label,k,type,active,desc){
    const a=data(), file=a[k],section=elem("section","group"+(active?" used":"")),top=elem("div","spread");
    top.append(elem("strong","",label),elem("small",active?"link":"",active?"本次启用":"本次停用"));
    const row=elem("div","slot"),detail=elem("div","file");
    const mediaType=type==="image"?"image":(videoPattern.test(file)?"video":"audio");
    const pick=()=>choose(k,type);
    detail.append(elem("b","",base(file)||"点击上传或拖到这里"),elem("span","",desc));
    const pic=cover(file,mediaType,active);
    if(!file){pic.disabled=false;pic.onclick=pick;}
    row.append(pic,detail,button(file?"替换":"上传",pick));
    if(file)row.append(button("×",()=>update(a=>a[k]=""),"","从工作流移除，不删除文件"));
    section.append(top,row);droppable(section,k,type);return section;
 }
 function choose(action,kind,idx){
   const input=elem("input");input.type="file";
   input.multiple=action==="add";
   input.accept=kind?ACCEPT[kind]+(action==="guide"?",video/*":""):Object.values(ACCEPT).join(",");
   input.onchange=()=>upload([...input.files],action,kind,idx);
   input.click();
 }
 function droppable(el,action,kind){
    for(const type of ["dragenter","dragover","dragleave","drop"])el.addEventListener(type,e=>{
       e.preventDefault();e.stopPropagation();
       el.classList.toggle("over",type==="dragover"||type==="dragenter");
       if(type==="drop")upload([...e.dataTransfer.files],action,kind);
    });
 }
 async function upload(files,action,kind,idx){
   if(!files.length||busy)return;
   if(action!=="add"&&files.length!==1){warn="这个位置只放一个文件。";render();return;}
   busy=true;notice="";warn="";const added=[],previous=read(node,"assets");
   area.inert=true;
   try{
    for(const [i,file] of files.entries()){
      const t=cat(file);
      if(!t||kind&&t!==kind&&!(action==="guide"&&t==="video")){warn+="文件类型不匹配 "+file.name+"  ";continue;}
      if(action==="add" && [...data().items,...added].filter(m=>m.kind===t&&m.enabled!==false).length>=LIMIT[t]){
        warn+=NAME[t]+"已达到启用上限。";continue;
      }
      const status=area.querySelector(".notice");if(status)status.textContent="正在上传 "+(i+1)+"/"+files.length+"  "+file.name;
      const fd=new FormData();fd.append("image",file,file.name);fd.append("subfolder","magi2_uploads");fd.append("type","input");
      const res=await api.fetchApi("/upload/image",{method:"POST",body:fd});
      if(!res.ok)throw Error(file.name+" 上传失败（"+res.status+"），请检查格式、大小或连接。");
      const info=await res.json();
      const path=((info.subfolder?info.subfolder+"/":"")+info.name).replace(/\\/g,"/");
      if(!info.name)throw Error("上传未返回文件名。");
      added.push({kind:t,file:path,enabled:true,sound:"mute"});
    }
   }catch(e){warn+=e.message;}
   finally{
     busy=false;area.inert=false;
     if(disposed)return;
     if(previous!==read(node,"assets")){warn="素材列表在上传过程中发生变化，请重新选择。";render();return;}
     const errors=warn;
     if(added.length)update(a=>{
       if(action==="add")a.items.push(...added);
       else if(action==="replace")a.items[idx].file=added[0].file;
       else if(action==="dub"){a.items[idx].dub=added[0].file;a.items[idx].sound="replace";}
       else a[action]=added[0].file;

       if(action==="add"&&!isRef())write(node,"mode",isFirst()?MODE[3]:MODE[2]);
       if(action==="first"&&!isFirst())write(node,"mode",isRef()?MODE[3]:MODE[1]);
       if(action==="guide"&&read(node,"track")===TRACK[0])write(node,"track",TRACK[1]);
     },"已加入 "+added.length+" 份素材。可在生成前关闭不使用的项目。");
     if(errors)warn=errors;
     if(!added.length)render();else summary();
   }
 }
 function nav(list,key){
    const el=elem("nav");el.setAttribute("aria-label",key==="mode"?"生成模式":"声音方式");
    for(const value of list){
     const b=button(value,()=>change(()=>write(node,key,value)),read(node,key)===value?"on":"");
     b.setAttribute("aria-pressed",String(read(node,key)===value));el.append(b);
    }
    return el;
 }
 async function copyTag(tag){
    try{await navigator.clipboard.writeText(tag);notice="已复制 "+tag+"，可粘贴到提示词中。";}
    catch{notice="素材编号 "+tag+"，请将该编号写入提示词。";}
    summary();
 }
 function item(row,i,nums,global){
    const active=isRef()&&row.enabled!==false;
    const cell=elem("div","item"+(active?" active":""));
    const on=elem("input");on.type="checkbox";on.checked=row.enabled!==false;on.title="启用 "+base(row.file);
    on.onchange=()=>update(a=>{a.items[i].enabled=on.checked;});
    const name=elem("div","file"),tags=elem("div","row");
    if(active){
      const kind=PREFIX[row.kind]+nums[row.kind],tag="ref_"+global;
      tags.append(button(tag,()=>copyTag(tag),"tag","复制全局编号"),button(kind,()=>copyTag(kind),"tag","复制分类编号"));
    }else tags.append(elem("small","tag off",NAME[row.kind]+" · "+(isRef()?"未勾选":"参考未启用")));
    const line=elem("span","",base(row.file));line.title=row.file;
    name.append(tags,line);
    const ops=elem("div","actions");
    if(row.kind==="video"){
      const menu=elem("select");menu.title="此视频的参考声音";
      for(const [k,label] of [["mute","静音"],["original","视频原声"],["replace","替换配音"]])menu.add(new Option(label,k));
      menu.value=row.sound||"mute";menu.onchange=()=>update(a=>{a.items[i].sound=menu.value;});
      ops.append(menu);
      if(menu.value==="replace"){
        const dub=button(row.dub?"换配音":"选配音",()=>choose("dub","audio",i),row.dub?"":"warn",row.dub||"上传配音");ops.append(dub);
        if(row.dub){
          const dubRow=elem("div","row");
          dubRow.append(button("▶ "+base(row.dub).slice(0,12),()=>preview(row.dub,"audio"),"tag",row.dub),
             button("×",()=>update(a=>{delete a.items[i].dub;a.items[i].sound="mute";}),"","移除配音并静音"));
          name.append(dubRow);
        }
      }
    }
    const move=delta=>update(a=>{const j=i+delta;if(j<0||j>=a.items.length)return;[a.items[i],a.items[j]]=[a.items[j],a.items[i]];},"顺序已调整，提示词中的参考编号请一并核对。");
    const up=button("↑",()=>move(-1),"","向上移动"),dn=button("↓",()=>move(1),"","向下移动");
    up.disabled=!i;dn.disabled=i===data().items.length-1;
    ops.append(button("换",()=>choose("replace",row.kind,i),"","替换文件"),up,dn,button("×",()=>update(a=>a.items.splice(i,1)),"","移除此项，保留磁盘原件"));
    cell.append(on,cover(row.file,row.kind,active),name,ops);return cell;
 }


 function statusKey(){
    return JSON.stringify([read(node,"mode"),read(node,"track"),read(node,"assets")]);
 }
 function summary(){
    const count=area.querySelector(".count"),status=area.querySelector(".status"),noticeEl=area.querySelector(".notice");
    if(!count||!status)return;
    let a;try{a=data();}catch{return;}
    const use=isRef(),enabled=use?a.items.filter(m=>m.enabled!==false):[];
    const ns=TYPES.map(k=>enabled.filter(m=>m.kind===k).length);
    count.textContent=ns.map((n,i)=>NAME[TYPES[i]]+" "+n+"/"+LIMIT[TYPES[i]]).join("    ·    ");
    const totals={audio:0,video:0};const warnings=[];
    for(const m of enabled){
      const seconds=durations.get(m.file);
      if(m.kind!=="image"&&seconds){
         totals[m.kind]+=seconds;
         if(seconds<1.9||seconds>30.1)warnings.push(base(m.file)+" 需 2–30 秒");
      }
      if(m.kind==="video"&&m.sound==="replace"&&!m.dub)warnings.push("请为 "+base(m.file)+" 选择替换配音");
    }
    TYPES.forEach((k,i)=>{if(ns[i]>LIMIT[k])warnings.push(NAME[k]+"超出上限");});
    for(const k of ["audio","video"])if(totals[k]>60.1)warnings.push(NAME[k]+"总时长超出 60 秒");
    if(isFirst()&&!a.first)warnings.push("请选择开场首帧");
    if(use&&!enabled.length)warnings.push("请至少启用一份参考素材");
    if(use){
      const text=String(read(node,"prompt")||"");
      const limits={ref:enabled.length,figure:ns[0],video:ns[1],audio:ns[2]};
      for(const match of text.matchAll(/\b(ref|figure|video|audio)_(\d+)\b/g)){
         if(Number(match[2])<1||Number(match[2])>limits[match[1]]){warnings.push("提示词中的 "+match[0]+" 没有对应的启用素材");break;}
      }
    }
    if(read(node,"track")!==TRACK[0]&&!a.guide)warnings.push("请选择引导音轨");
    const refInfo=use?"视频 "+totals.video.toFixed(1)+" / 60 秒 · 独立音频 "+totals.audio.toFixed(1)+" / 60 秒":"当前模式不读取参考列表";
    status.textContent=warnings.join("  ·  ")||refInfo;
    status.classList.toggle("warn",!!warnings.length);
    if(!busy){noticeEl.textContent=warn||notice||"点击编号复制。排序或启停后请核对提示词中的编号。";noticeEl.classList.toggle("fail",!!warn);}
 }
 function render(){
    if(disposed)return;
    const t=TRACK.indexOf(read(node,"track"));
    const prev=host.scrollTop,oldlist=area.querySelector(".refs")?.scrollTop||0;
    area.replaceChildren();last=statusKey();const serial=++ticket;
    let a;
    area.append(nav(MODE,"mode"),nav(TRACK,"track"));
    try{a=data();}
    catch(e){
       area.append(elem("span","fail","素材记录格式异常。请重新载入原工作流，或清空素材列表。"),
         button("重置素材",()=>change(()=>write(node,"assets",JSON.stringify({version:1,first:"",guide:"",items:[]})))));
       return;
    }
    const slots=elem("div","grid");slots.append(slot("开场首帧","first","image",isFirst(),"只用于开场"),slot("引导音轨","guide","audio",t>0,"音频或带声视频"));
    area.append(slots);
    const shelf=elem("section","group"+(isRef()?" used":"")),headRow=elem("div","spread");
    headRow.append(elem("strong","","参考列表"),elem("span","count pill"));shelf.append(headRow);
    const act=elem("div","spread"),files=elem("div","actions"),switches=elem("div","actions");
    TYPES.forEach(k=>files.append(button("＋ "+NAME[k],()=>choose("add",k),"link","可多选"+NAME[k])));
    switches.append(button("全选",()=>update(a=>a.items.forEach(m=>m.enabled=true))),button("全关",()=>update(a=>a.items.forEach(m=>m.enabled=false))));
    act.append(files,switches);shelf.append(act);
    const drop=elem("div","tray","拖放多个文件到这里   ·   每段视频或独立音频 2–30 秒");droppable(drop,"add",null);shelf.append(drop);
    const tray=elem("div","refs"),cnt={image:0,video:0,audio:0};let total=0;
    a.items.forEach((m,j)=>{
       if(isRef()&&m.enabled!==false){cnt[m.kind]++;total++;}
       tray.append(item(m,j,cnt,total));
    });
    shelf.append(tray,elem("div","status"));area.append(shelf);
    const bottom=elem("div","foot");bottom.append(elem("small","notice"));area.append(bottom);summary();
    requestAnimationFrame(()=>{if(!disposed&&serial===ticket){host.scrollTop=prev;tray.scrollTop=oldlist;}});
 }
 let previousPrompt="";
 const timer=setInterval(()=>{
    if(disposed||busy||!node.graph||!host.isConnected)return;
    if(statusKey()!==last)render();
    else if(isRef()&&read(node,"prompt")!==previousPrompt){
       previousPrompt=read(node,"prompt");summary();
    }
 },500);
 const removed=node.onRemoved;
 node.onRemoved=function(...args){
    disposed=true;
    clearInterval(timer);
    panels.delete(node);
    return removed?.apply(this,args);
 };
 for(const k of ["mousedown","pointerdown","dblclick","wheel","keydown","keyup","contextmenu"])host.addEventListener(k,e=>e.stopPropagation());
 panels.set(node,render);
 requestAnimationFrame(render);
}
function refresh(node){
 if(node.comfyClass!==NODE)return;
 mount(node);
 panels.get(node)?.();
}
app.registerExtension({
 name:"dapao.tela.magi2.media",
 nodeCreated(n){if(n.comfyClass===NODE)mount(n);},
 loadedGraphNode(n){if(n.comfyClass===NODE)requestAnimationFrame(()=>refresh(n));},
 afterConfigureGraph(){for(const n of app.graph?._nodes||[])if(n.comfyClass===NODE)refresh(n);}
});
