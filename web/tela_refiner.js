import {app} from "../../scripts/app.js";
import {api} from "../../scripts/api.js";

const TYPE="DapaoTelaMagi2Refiner";
const slots=new WeakMap();
const field=(node,name)=>node?.widgets?.find(w=>w.name===name);
const get=(n,k)=>field(n,k)?.value;
const upstream=(n,k)=>{try{const i=n?.inputs?.findIndex(p=>p.name===k);return n?.graph&&i>=0?n.getInputNode?.(i):null;}catch{return null;}};
const source=node=>upstream(upstream(node,"options"),"server");
const keyPattern=/^\d{8}_\d{6}_\d{3,4}x\d{3,4}_s\d{1,10}_[a-f0-9]{8}$/;
const url=filename=>api.apiURL("/view?"+new URLSearchParams({type:"output",subfolder:"MAGI-2/Refiner",filename}));
function update(node,name,value){
    const w=field(node,name);
    if(!w)return;
    w.value=value;
    w.callback?.(value);
    node.graph?.change?.();
    node.setDirtyCanvas?.(true,true);
}
function dims(w,h,kind){
    // Match the refiner's Python round even when a side lands on a half multiple.
    const nearest=x=>x%1===0.5?2*Math.round((x-.5)/2):Math.round(x);
    const side=(n,long)=>n%(long?112:128)===0 ? n*(long?15/7:17/8) :
        n%(long?128:112)===0 ? n*(long?17/8:15/7) : nearest(n*17/128)*16;
    if(kind===2)return [w*2,h*2];
    const pair=[side(w,w>h),side(h,h>w)].map(Math.round);
    if(!kind&&pair.includes(1920)&&pair.includes(1088))return pair.map(v=>v===1088?1080:v);
    return pair;
}
function mount(node){
    if(slots.has(node)||!node.addDOMWidget||!field(node,"take"))return;
    const host=document.createElement("div");
    host.className="dapao-refiner";
    const dom=host.attachShadow({mode:"open"});
    dom.innerHTML='<style>:host{display:block;color:#e3edf3;background:#16232c;border:1px solid #324957;border-radius:9px;box-sizing:border-box;font:13px/1.45 "Microsoft YaHei UI",sans-serif;overflow:hidden;height:100%;min-width:0}section{padding:10px;display:grid;gap:8px}b{color:#80e3ec;font-size:14px}p{margin:0;line-height:1.55;overflow-wrap:anywhere;white-space:pre-line;color:#c1d2de}nav{display:flex;gap:6px}button{flex:1;border:1px solid #405261;border-radius:6px;background:#203440;color:#deebf4;font:inherit;padding:6px 2px;cursor:pointer}button:disabled{opacity:.4;cursor:default}button.on{background:#13627a;color:#fff}button:hover:not(:disabled){border-color:#5ac9d8}button.go{color:#09282e;background:#53d7d3;font-weight:700}video{width:100%;background:#0b1217;object-fit:contain;height:395px;border-radius:6px}video[hidden],p[hidden]{display:none}.receipt{font-size:12px;white-space:pre-line;overflow:auto;max-height:108px;user-select:text}.cap{min-height:40px}.status{color:#ffc985}</style>'+
        '<section><b>底片与精修</b><p class="cap"></p><nav><button data-id="base">查看底片</button><button data-id="after">查看精修</button><button data-id="refresh">刷新列表</button></nav><video controls playsinline preload="metadata" hidden></video><p class="receipt"></p><nav><button data-id="new">切到新底片</button><button data-id="finish" class="go">切到只精修</button></nav><p class="status"></p></section>';
    const el=s=>dom.querySelector(s);
    const video=el("video"),base=el('[data-id="base"]'),after=el('[data-id="after"]'),note=el(".status"),receipt=el(".receipt");
    const btnNew=el('[data-id="new"]'),btnFinish=el('[data-id="finish"]');
    let selected="",result="",shown="",signature="",series=null,previousMode=null,previousIndex=-1;
    const clips=document.createElement("select");
    clips.style.cssText="width:100%;min-height:28px;background:#203440;color:#def;border-radius:5px";
    clips.hidden=true;
    video.before(clips);
    const openClip=()=>{
        if(!series)return;
        const compare=series.stage?.[0]==="movie"&&previousIndex>=0&&previousIndex<2&&clips.selectedIndex<2;
        const current=compare&&video.readyState>=1?video.currentTime:0;
        previousIndex=clips.selectedIndex;
        video.pause();video.onloadedmetadata=()=>{if(current>0)video.currentTime=Math.min(current,video.duration-.04);};shown="seq";
        const index=clips.selectedIndex-1;
        const isSource=series.stage?.[0]==="movie"&&index===0;
        const filename=index<0?series.filename[0]:isSource?series.source[0]:series.parts[index-(series.stage?.[0]==="movie"?1:0)];
        const subfolder="MAGI-2/Segments"+(index<0||isSource?"":"/"+series.subdir[0]);
        video.style.height="334px";
        video.src=api.apiURL("/view?"+new URLSearchParams({type:"output",subfolder,filename}));
        video.hidden=false;
    };
    clips.onchange=openClip;
    const seamOps=document.createElement("nav");
    const again=document.createElement("button"),refresh=document.createElement("button");
    again.textContent="切到只修接缝";again.className="go";refresh.textContent="刷新续拍列表";
    const grade=document.createElement("button");grade.className="go";grade.textContent="切到 1080P 二阶";
    grade.onclick=()=>switchTo(5);
    seamOps.append(refresh,again,grade);clips.before(seamOps);
    again.onclick=()=>switchTo(4);
    refresh.onclick=async()=>{
        try {
            const def=await (await api.fetchApi("/object_info/"+TYPE,{cache:"no-store"})).json();
            const values=def[TYPE].input.optional.episode[0];
            if(!Array.isArray(values))throw Error();
            field(node,"episode").options.values=values;
            draw(true);note.textContent="列表已更新。上方选择历史任务，再切到只修接缝。";
        }catch{note.textContent="刷新失败，请检查本机 ComfyUI。";}
    };
    const show=(fn,match=false)=>{
        if(!fn||shown===fn)return;
        const when=match&&video.readyState>=1?video.currentTime:0;
        shown=fn;
        video.pause();
        video.onloadedmetadata=()=>{
            if(when>0&&fn===shown&&Number.isFinite(video.duration)){
                video.currentTime=Math.min(when,Math.max(0,video.duration-.04));
            }
        };
        video.src=url(fn);
        video.hidden=false;
        base.classList.toggle("on",fn.endsWith("_base.mp4"));
        after.classList.toggle("on",fn===result);
    };
    video.onerror=()=>{if(shown)note.textContent="预览文件未找到。请确认本机输出目录或刷新底片列表。";};
    base.onclick=()=>show(selected+"_base.mp4",true);
    after.onclick=()=>show(result,true);
    function draw(force=false){
        const start=source(node),media=upstream(node,"options");
        const key=get(node,"take");
        const token=[key,get(node,"output_size"),get(node,"strength"),get(start,"phase"),get(start,"draft_preset"),get(media,"width"),get(media,"height"),get(media,"seconds"),get(media,"fps"),get(start,"segment_seconds"),get(start,"seam_frames"),get(start,"prefer_shots"),get(node,"episode"),result].join("|");
        if(signature===token&&!force)return;
        signature=token;
        if(selected!==key){
            selected=key;
            result="";shown="";receipt.textContent="";
            video.onloadedmetadata=null;video.pause();video.removeAttribute("src");video.hidden=true;
            if(keyPattern.test(key))show(key+"_base.mp4");
        }
        const valid=keyPattern.test(selected);
        const phase=field(start,"phase");
        const mode=phase?.options?.values?.indexOf(phase.value);
        const segmented=mode===3||mode===4||mode===5;
        const episode=get(node,"episode");
        const known=/^\d{8}_\d{6}_[a-f0-9]{8}(?:_\d{3,4}x\d{3,4}_cut(?:[0-9]|1[012])_[a-f0-9]{8})?$/.test(episode);
        const handles=Number(get(start,"seam_frames")||0);
        seamOps.style.display=segmented?"":"none";
        again.disabled=!known;grade.disabled=!known;
        if(series&&episode!==(series.episode?.[0]||series.subdir[0])){series=null;shown="";video.pause();video.hidden=true;receipt.textContent="";}
        const changed=previousMode!==mode;previousMode=mode;
        clips.hidden=!segmented||!series;
        btnNew.parentElement.style.display=segmented?"none":"";
        base.parentElement.style.display=segmented?"none":"";
        if(segmented){
            const span=Number(get(start,"segment_seconds")||5),seconds=Number(get(media,"seconds"));
            el("b").textContent=mode===4?"只修接缝 · 不重新生成":"分段续拍 · 原生直出";
            el(".cap").textContent=get(media,"width")+"×"+get(media,"height")+" · "+get(media,"fps")+" fps · "+seconds+" 秒 · "+Math.ceil(seconds/span)+" 段（目标 "+span+" 秒）";
            // Both modes ignore the Refiner settings.
            if(mode===4)el(".cap").textContent=known?"复用 "+episode+" 的已存片段。":"先在上面选择一组历史分段。";
            note.textContent=(handles?("接缝前后各 "+handles+" 帧 · 实际可用范围以已存余帧为准。"):"关闭智能选帧，仅裁去重复帧。")+(mode===4?"仅调切点，不重画人脸。":"忽略精修参数。");
            if(mode===3&&get(start,"prefer_shots"))note.textContent="分镜优先 · 有参考图和编号时间轴时，尽量在换镜处另起一段。同镜头仍用首帧衔接。";
            if(mode===5){
                el("b").textContent="成片二阶 · 固定 1080P / 25 fps";
                el(".cap").textContent=known?"复用 "+episode+" 的 720P 视频与声音。":"请在上方选择 720P 续拍任务。";
                note.textContent="使用上方强度、模型和一步 LoRA；忽略底片尺寸。点 Run 只做二阶。";
            }
            if(changed){
                video.pause();video.hidden=true;receipt.textContent=series?.text?.[0]||"点击 Run 运行整张图。可写【第1段】【第2段】等分段提示词。";
                if(mode===5&&!series)receipt.textContent="原片保留，二阶单独输出。缺少片段时停止，不重新采样。";
                if(mode===4&&!series)receipt.textContent="选择续拍任务，回到 #18 调整帧数，再点 Run。原成片会保留。";
                if(series)openClip();
            }
            return;
        }
        video.style.height="395px";
        if(changed&&shown==="seq"){shown="";video.pause();video.hidden=true;receipt.textContent="";if(valid)show(selected+"_base.mp4");}
        if(changed&&!valid)receipt.textContent="";
        btnNew.disabled=!phase;
        btnFinish.disabled=!phase||!valid;
        base.disabled=!valid;after.disabled=!result;
        el("b").textContent=phase?.value||"请连接自动启动与智能素材节点";
        let wh=[Number(get(media,"width")),Number(get(media,"height"))];
        const preset=get(start,"draft_preset")||"";
        if(preset.startsWith("横版"))wh=[896,512];
        if(preset.startsWith("竖版"))wh=[512,896];
        if(mode===2&&valid)wh=selected.split("_")[2].split("x").map(Number);
        const size=field(node,"output_size");
        const pair=dims(...wh,size.options.values.indexOf(size.value));
        const target=wh.join("×")+"  ·  12.5 fps   →   "+pair.join("×")+"  ·  25 fps";
        if(mode===2&&valid&&!pair)btnFinish.disabled=true;
        const retired=String(get(node,"output_size")).includes("720P")||preset.includes("720P");
        if(retired||(mode===2&&valid&&Math.min(...pair)===720)){
            el(".cap").textContent="720P 精修易重影，已停用。请到 #18 选择分段续拍或直接出片。";
            note.textContent="旧版设置请重新选择。";btnFinish.disabled=true;return;
        }
        el(".cap").textContent=mode===0?"沿用作者的生成节点。直接出片不写入精修缓存。":mode===2&&!valid?"没有选中缓存。先出底片，或在上方选择已有记录。":target+"\n"+(mode===2?"只读已选底片，忽略当前素材和种子。":"生成后自动选中这条底片，再点下方「切到只精修」。");
        note.textContent=mode===2?(!pair?"请选择匹配的尺寸再运行。":"调整强度后点 Run，可反复精修原底片。"):mode===1?"点击 Run 生成新底片。":"";
    }
    function switchTo(i){
        const parent=source(node),w=field(parent,"phase");
        if(!w||!w.options?.values?.[i])return;
        update(parent,"phase",w.options.values[i]);draw(true);
    }
    btnNew.onclick=()=>switchTo(1);
    btnFinish.onclick=()=>{if(keyPattern.test(selected))switchTo(2);};
    el('[data-id="refresh"]').onclick=async()=>{
        try{
            const response=await api.fetchApi("/object_info/"+TYPE,{cache:"no-store"});
            const def=(await response.json())[TYPE].input.required;
            for(const k of ["take","refiner_model","adapter"]){
                const w=field(node,k);
                if(Array.isArray(def[k]?.[0]))w.options.values=def[k][0];
            }
            draw(true);note.textContent="已刷新。选择底片后点「切到只精修」。";
        }catch{note.textContent="读取底片列表失败，请检查 ComfyUI 连接。";}
    };
    const item=node.addDOMWidget("tela_refiner_panel","dapaoRefiner",host,{serialize:false,hideOnZoom:false,getValue:()=>"",setValue:()=>{}});
    item.serialize=false;item.computeSize=w=>[w,702];
    const timer=setInterval(()=>{if(host.isConnected)draw()},460);
    const old=node.onRemoved;
    node.onRemoved=function(...args){clearInterval(timer);video.pause();video.removeAttribute("src");slots.delete(node);return old?.apply(this,args);};
    slots.set(node,{draw,done(data){
        if(data.stage?.[0]==="segments"||data.stage?.[0]==="movie"){
            const ep=field(node,"episode"),id=data.episode?.[0]||data.subdir[0];
            if(ep&&!ep.options.values.includes(id))ep.options.values=[ep.options.values[0],id,...ep.options.values.slice(1)];
            update(node,"episode",id);series=data;previousIndex=-1;clips.replaceChildren();
            for(const label of [...(data.stage[0]==="movie"?["1080P 二阶成片","720P 来源"]:["完整成片"]),...data.parts.map((_,i)=>"第 "+(i+1)+" 段 · 含接帧余量")]){
                const o=document.createElement("option");o.textContent=label;clips.append(o);
            }
            clips.selectedIndex=0;receipt.textContent=data.text[0];draw(true);openClip();return;
        }
        const key=data.selected?.[0];
        if(!keyPattern.test(key)){draw(true);return;}
        const w=field(node,"take");
        if(!w.options.values.includes(key))w.options.values=[w.options.values[0],key,...w.options.values.slice(1)];
        update(node,"take",key);draw(true);
        const fn=data.filename?.[0];
        if(typeof fn==="string"&&fn.startsWith(key+"_")&&fn.endsWith(".mp4")){
            result=data.stage?.[0]==="finish"?fn:"";
            show(fn);receipt.textContent=data.text?.[0]||"";draw(true);
        }
    }});
    draw(true);
}
app.registerExtension({
    name:"dapao.tela.magi2.refiner",
    beforeRegisterNodeDef(Type,def){
        if(def.name!==TYPE)return;
        const prior=Type.prototype.onExecuted;
        Type.prototype.onExecuted=function(data){const out=prior?.apply(this,arguments);mount(this);slots.get(this)?.done(data);return out;};
    },
    nodeCreated(node){if(node.comfyClass===TYPE)mount(node);},
    loadedGraphNode(node){if(node.comfyClass===TYPE){mount(node);slots.get(node)?.draw(true);}}
});
