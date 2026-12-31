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
    if(kind===3||(kind===0&&Math.max(w,h)===592&&Math.min(w,h)===336)){
        if(!Math.min(w,h)||Math.abs(Math.max(w,h)/Math.min(w,h)/(16/9)-1)>.04||
           Math.max(w,h)>=1280||Math.min(w,h)>=720)return null;
        return w>h?[1280,720]:[720,1280];
    }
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
    let selected="",result="",shown="",signature="";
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
        const token=[key,get(node,"output_size"),get(node,"strength"),get(start,"phase"),get(start,"draft_preset"),get(media,"width"),get(media,"height"),get(media,"seconds"),result].join("|");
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
        btnNew.disabled=!phase;
        btnFinish.disabled=!phase||!valid;
        base.disabled=!valid;after.disabled=!result;
        el("b").textContent=phase?.value||"请连接自动启动与智能素材节点";
        let wh=[Number(get(media,"width")),Number(get(media,"height"))];
        const preset=get(start,"draft_preset")||"";
        if(preset.startsWith("横版"))wh=preset.includes("720P")?[592,336]:[896,512];
        if(preset.startsWith("竖版"))wh=preset.includes("720P")?[336,592]:[512,896];
        if(mode===2&&valid)wh=selected.split("_")[2].split("x").map(Number);
        const size=field(node,"output_size");
        const pair=dims(...wh,size.options.values.indexOf(size.value));
        const target=!pair?"720P 需要小于 720P 的宽屏底片，建议 592×336 或 336×592。":wh.join("×")+"  ·  12.5 fps   →   "+pair.join("×")+"  ·  25 fps";
        if(mode===2&&valid&&!pair)btnFinish.disabled=true;
        el(".cap").textContent=mode===0?"沿用作者的生成节点。直接出片不写入精修缓存。":mode===2&&!valid?"没有选中缓存。先出底片，或在上方选择已有记录。":target+"\n"+(mode===2?"只读已选底片，忽略当前素材和种子。":"生成后自动选中这条底片，再点下方「切到只精修」。");
        note.textContent=mode===2?(!pair?"请选择匹配的尺寸再运行。":"调整强度后点 Run，可反复精修原底片。"):mode===1?"点击 Run 生成新底片。":"";
        if(mode!==0&&pair&&(mode===1||valid)&&size?.options?.values?.indexOf(size.value)===3){
            const factor=Math.max(...pair)/Math.max(...wh);
            if(factor<1.90||factor>2.35)note.textContent="当前倍率 "+factor.toFixed(2)+" 倍，高速动作可能出现拖影。建议在 #18 选 720P 预设重新出底片。";
        }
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
