import {app} from "../../scripts/app.js";
import {api} from "../../scripts/api.js";
import {visibleWhen} from "./tela_visibility.js";

const SETTINGS="DapaoTelaMagi2Generate", VIDEO="DapaoTelaMagi2Video";
const panels=new WeakMap();
const field=(n,k)=>n?.widgets?.find(w=>w.name===k);
const get=(n,k)=>field(n,k)?.value;
const wired=(n,k)=>n.inputs?.some(x=>x.name===k&&x.link!=null);
function loraHint(on,file,count){
    if(!on)return "关闭加速 LoRA 可试 16 步";
    const version=String(file).match(/dmd2_v([34])_4-6step/i)?.[1];
    if(!version)return "按所选加速模型设置步数";
    if(Number(count)===4)return "4 步快动作易重影，建议 6 步";
    return version==="3"?"V3 建议 6 步，细节可试 8 步":"V4 实验版，建议 6 步";
}
const css=[
  ":host{display:block;font:14px/1.5 'Microsoft YaHei UI','Segoe UI',sans-serif;color:#f1f6fa;background:#14212b;height:100%;min-width:0;overflow:auto;border:1px solid #324957;border-radius:10px;box-sizing:border-box;scrollbar-width:thin}",
  "*{box-sizing:border-box}section{padding:14px;display:grid;gap:12px}label,.row{display:flex;align-items:center;gap:12px;justify-content:space-between;color:#c3d4df;min-width:0}",
  "button,input,select{background:#203341;border:1px solid #3b5666;border-radius:6px;color:#e3eef7;font:inherit;min-width:0;min-height:33px;padding:5px 9px}button,select{cursor:pointer}button:hover,input:hover,select:hover{border-color:#53c9db}",
  "input{width:100%;font-variant-numeric:tabular-nums}button:disabled,input:disabled,select:disabled{opacity:.6;cursor:default}.pair{display:grid;grid-template-columns:1fr 1fr;gap:18px}select{min-width:90px}",
  ".seed{display:grid;grid-template-columns:72px minmax(100px,1fr) auto;gap:10px}button[role=switch]{border:0;display:flex;gap:9px;padding:0;align-items:center;background:none}",
  "button[role=switch]:after{content:'';display:inline-block;width:35px;height:19px;border-radius:12px;background:radial-gradient(circle at 9.5px 50%,#deebf3 6px,transparent 7px),#486070}",
  "button[aria-checked=true]{color:#75dcec}button[aria-checked=true]:after{background:radial-gradient(circle at 25.5px 50%,#082331 6px,transparent 7px),#42c6e5}",
  "small{font-size:12px;color:#a9c2d2}p{margin:0;color:#a9c2d2;overflow-wrap:anywhere;white-space:pre-line}hr{height:1px;background:#324957;border:0;width:100%;margin:0}",
    "[hidden]{display:none!important}"
].join("");
function upstream(n,key){
    const i=n.inputs?.findIndex(x=>x.name===key);
    try{return i>=0?n.getInputNode(i):null;}catch{return null;}
}
function edit(n,name,v){
    const w=field(n,name);
    if(!w||w.value===v||wired(n,name))return;
    n.graph?.beforeChange?.(n);
    try{w.value=v;w.callback?.(v);n.graph?.change?.();n.setDirtyCanvas?.(true,true);}
    finally{n.graph?.afterChange?.(n);}
}
function panel(n,key,height){
    const host=document.createElement("div");
    host.className=key;
    const root=host.attachShadow({mode:"open"});
    const style=document.createElement("style");style.textContent=css;root.append(style);
    const box=document.createElement("section");root.append(box);
    const w=n.addDOMWidget(key,key,host,{serialize:false,hideOnZoom:false,getHeight:()=>height,
        getMinHeight:()=>height,getMaxHeight:()=>height,surfaces:{canvas:"shown",vueNode:"shown",panel:"never"}});
    w.serialize=false;w.computeSize=width=>[width,height];
    for(const type of ["mousedown","pointerdown","dblclick","wheel","keydown","keyup"])host.addEventListener(type,e=>e.stopPropagation());
    return {host,root,box,el:s=>box.querySelector(s)};
}
let loraTip="";
function setup(n){
    const keys=["seed","control_after_generate","steps","use_lora","vram_mode","auto_release"];
    if(!keys.every(k=>field(n,k)))return;
    const {host,root,box,el}=panel(n,"dapao-tela-run",245);
    keys.forEach(k=>visibleWhen(n,k,false));
    box.innerHTML='<div class="seed row"><span>随机种子</span><input aria-label="随机种子" type="number" min="0" max="4294967295" step="1"><button role="switch" aria-label="锁定种子" data-k="control_after_generate">锁定种子</button></div>'+
        '<small class="seedHint"></small><hr><div class="pair"><div class="row accel">加速 LoRA<button role="switch" aria-label="加速 LoRA" data-k="use_lora"></button></div><label>采样步数<select aria-label="采样步数"></select></label></div>'+
        '<small class="speed"></small><div class="pair"><label>显存模式<select aria-label="显存模式"></select></label><div class="row release">自动释放显存<button role="switch" aria-label="自动释放显存" data-k="auto_release"></button></div><small class="released">完成后自动释放显存</small></div>';
    el(".accel").title=loraTip;
    const seed=el("input"),steps=el('[aria-label="采样步数"]'),mem=el("select[aria-label=显存模式]");
    for(const v of field(n,"vram_mode").options.values)mem.add(new Option(v,v));
    const lock=()=>get(n,"control_after_generate")==="fixed";
    const media=()=>n.graph?._nodes?.find(x=>x.type==="DapaoTelaMagi2Media"&&upstream(x,"server")===n);
    let sig="";
    const draw=()=>{
        const fps=Number(get(media(),"fps"));
        const current=JSON.stringify([fps,...keys.map(k=>[get(n,k),wired(n,k)])]);
        if(sig===current)return;
        sig=current;
        if(root.activeElement!==seed)seed.value=get(n,"seed");
        seed.disabled=!!wired(n,"seed");
        el(".seedHint").textContent=lock()?"输入不变，再点运行只精修原片。换种子可生成新视频。":"每次运行更换种子。要精修，请先锁定种子再生成。";
        const on=!!get(n,"use_lora");
        const count=get(n,"steps");
        if(!steps.length){
            for(let i=4;i<=10;i++)steps.add(new Option(i+" 步",String(i)));
            const group=document.createElement("optgroup");group.label="其他步数";
            for(let i=1;i<=(original?32:100);i++)if(i<4||i>10)group.append(new Option(i+" 步",String(i)));
            steps.append(group);
        }
        steps.value=count;steps.disabled=!!wired(n,"steps");mem.value=get(n,"vram_mode");mem.disabled=!!wired(n,"vram_mode");
        el(".speed").textContent=loraHint(on,loraTip,count);
        for(const b of box.querySelectorAll("button")){
            const k=b.dataset.k,isLock=k==="control_after_generate",value=isLock?lock():get(n,k);
            b.setAttribute("aria-checked",String(value));b.disabled=!!wired(n,isLock?"seed":k);
            if(!isLock)b.textContent=value?"开启":"关闭";
        }
        el(".release").hidden=fps===12.5;el(".released").hidden=fps!==12.5;
    };
    seed.onchange=()=>{if(seed.value!==""&&seed.checkValidity())edit(n,"seed",Number(seed.value));seed.value=get(n,"seed");draw();};
    seed.onkeydown=e=>{if(e.key==="Enter")seed.blur();};
    steps.onchange=()=>{edit(n,"steps",Number(steps.value));draw();};
    mem.onchange=()=>{edit(n,"vram_mode",mem.value);draw();};
    for(const b of box.querySelectorAll("button"))b.onclick=()=>{
        const k=b.dataset.k;
        edit(n,k,k==="control_after_generate"?(lock()?"randomize":"fixed"):!get(n,k));
        draw();
    };
    return {host,draw};
}
function video(n){
    const {host,box,el}=panel(n,"dapao-tela-video",172);
    box.style.cssText="padding:12px;gap:7px";
    box.innerHTML='<strong>等待运行</strong><p class="next"></p><small class="dims"></small><small class="path"></small>';
    const head=el("strong"),next=el(".next"),dims=el(".dims"),path=el(".path");
    let active="",promptId="",last="",stage="",stamp="";
    const linkedSave=()=>n.graph?._nodes?.find(x=>x.type==="SaveVideo"&&upstream(x,"video")===n);
    const origin=()=>upstream(n,"options");
    function state(title,hint){
        head.textContent=title;next.textContent=hint;
    }
    function draw(){
        const media=origin(),control=media&&upstream(media,"server");
        let w=Number(get(media,"width")),h=Number(get(media,"height"));
        const fps=Number(get(media,"fps"));
        if(!w||!h){state("请连接智能素材节点","");return;}
        const size=field(n,"output_size"),kind=size.options.values.indexOf(size.value);
        const base=w+"×"+h;
        if(fps===25&&kind===0&&base==="1280×720"){w=896;h=512;}
        if(fps===25&&kind===0&&base==="720×1280"){w=512;h=896;}
        const nearest=x=>x%1===.5?2*Math.round((x-.5)/2):Math.round(x);
        const side=(x,long)=>x%(long?112:128)===0?x*(long?15/7:17/8):x%(long?128:112)===0?x*(long?17/8:15/7):nearest(x*17/128)*16;
        let pair=kind===2?[w*2,h*2]:[side(w,w>h),side(h,h>w)].map(Math.round);
        if(!kind&&pair.includes(1920)&&pair.includes(1088))pair=pair.map(d=>d===1088?1080:d);
        const caption=Math.min(...pair)===720?"720P 精修易重影，已停用。请更换精修尺寸。":
          "原片 "+base+" · "+fps+" 帧/秒　→　精修 "+pair.join("×")+" · 25 帧/秒";
        if(dims.textContent!==caption)dims.textContent=caption;
        const save=linkedSave(),prefix=get(save,"filename_prefix")||"";
        const info=JSON.stringify([get(control,"seed"),get(control,"steps"),get(control,"use_lora"),get(media,"prompt"),
            get(media,"assets"),get(media,"seconds"),base,fps]);
        if(!active&&info!==stamp){
            if(stamp)last="";
            stamp=info;
            if(!last)state("等待运行","首次运行生成原片。保留种子和输入，再点运行只精修。");
        }
        if(!last){
            const dest=save?"保存到 ComfyUI/output/"+prefix.split("/").slice(0,-1).join("/"):"请连接「保存视频」节点";
            if(path.textContent!==dest)path.textContent=dest;
        }
    }
    const listen=[];
    function listenTo(name,fn){
        const handler=e=>fn(e.detail||{});
        listen.push([name,handler]);api.addEventListener(name,handler);
    }
    const is=(a,b)=>a!=null&&b!=null&&String(a)===String(b);
    listenTo("executing",ev=>{
        const id=typeof ev==="object"?ev.display_node??ev.node:ev;
        if(is(id,origin()?.id)){
            active="media";last="";stage="";promptId=ev.prompt_id||"";
            state("正在准备素材","正在检查种子、参考素材和生成参数。");
        }else if(is(id,n.id)){
            active="process";state("正在处理视频","正在匹配原片。");
        }else if(is(id,linkedSave()?.id)){
            active="saving";state("正在保存视频","保存完成后可在下方播放。");
        }
    });
    listenTo("dapao.tela.stage",ev=>{
        if(!is(ev.node,n.id)||promptId&&ev.prompt_id&&ev.prompt_id!==promptId)return;
        active=stage=ev.stage;
        state(stage==="refine"?"正在精修原片":"正在生成原片",stage==="refine"?"已找到相同输入，跳过主模型。":"由本机 TELA 生成，完成后自动保存。");
    });
    listenTo("progress",ev=>{
        if(!is(ev.node,n.id)||!["refine","base"].includes(active)||!ev.max)return;
        if(ev.value>=ev.max)next.textContent="正在解码视频和声音。";
        else next.textContent=(stage==="refine"?"精修":"生成")+"进度 "+ev.value+" / "+ev.max;
    });
    listenTo("executed",ev=>{
        if(!is(ev.display_node??ev.node,linkedSave()?.id))return;
        const output=ev.output||{};
        const f=Object.values(output).flat().find(x=>x?.filename);
        active="";last=stage||"base";
        state(stage==="refine"?"精修视频已保存":"原片已保存",stage==="refine"?"精修与原片分别保存。":"满意就保持种子和输入，再点运行精修。");
        if(f)path.textContent="ComfyUI/output/"+[f.subfolder,f.filename].filter(Boolean).join("/");
    });
    for(const type of ["execution_error","execution_interrupted"])listenTo(type,ev=>{
        if(active&&(!promptId||!ev.prompt_id||promptId===ev.prompt_id)){
            active="";state(type==="execution_error"?"运行失败":"运行已停止","请查看 ComfyUI 的任务信息。");
        }
    });
    return {host,draw,done(data){
        stage=data.stage?.[0]||stage;
        active="saving";
        state(stage==="refine"?"精修完成，正在保存":"生成完成，正在保存","种子 "+data.seed?.[0]);
    },stop(){for(const [name,fn]of listen)api.removeEventListener(name,fn);}};
}
function mount(n){
    if(!n.addDOMWidget||panels.has(n))return;
    const p=n.comfyClass===SETTINGS?setup(n):n.comfyClass===VIDEO?video(n):null;
    if(!p)return;
    panels.set(n,p);
    const timer=setInterval(()=>{if(p.host.isConnected)p.draw();},300);
    const prior=n.onRemoved;
    n.onRemoved=function(...args){clearInterval(timer);p.stop?.();panels.delete(n);return prior?.apply(this,args);};
    requestAnimationFrame(p.draw);
}
app.registerExtension({
    name:"dapao.tela.magi2.run",
    beforeRegisterNodeDef(Type,def){
        if(def.name===SETTINGS)loraTip=def.input.required.use_lora[1].tooltip;
        if(def.name!==VIDEO)return;
        const prior=Type.prototype.onExecuted;
        Type.prototype.onExecuted=function(data){const result=prior?.apply(this,arguments);mount(this);panels.get(this)?.done(data);return result;};
    },
    nodeCreated(n){if([SETTINGS,VIDEO].includes(n.comfyClass))mount(n);},
    loadedGraphNode(n){if([SETTINGS,VIDEO].includes(n.comfyClass)){mount(n);panels.get(n)?.draw();}}
});

// A single generation panel on #21. ComfyUI still owns the widgets and queue.
const STUDIO="DapaoTelaMagi2Studio", REFINE="DapaoTelaMagi2Refine";
const ORIGINAL="DapaoMagi2OriginalStudio", QREF="DapaoMagi2OriginalRefine";
const isRefiner=type=>type===REFINE||type===QREF;
export function mountStudio(n,refreshMedia){
    const original=n.comfyClass===ORIGINAL;
    if(panels.has(n))return;
    const keys=["width","height","seconds","fps","seed","control_after_generate","steps","vram_mode","auto_release",
        "use_lora","spark_enabled","spark_topk","checkpoint","text_encoder","vae","audio_decoder","turbo_vae","lora","lora_strength",
        "sampler","shift","knots","step_cache","ref_tokens","ref_cache","latent_upscaler","controlnet","spark_warmup","extra_options"];
    if(original){
        keys.splice(keys.indexOf("auto_release"),1);
        keys.push("sampler_name","scheduler","speed_mode","top_k","video_shift","audio_shift","attention_backend",
            "save_resume_checkpoint","skip_layers","tile_size","ram_gb","vram_cache_gb","experts_per_batch",
            "token_chunk","prefetch","fast_grouped_mm","direct_io","progressive_experts_dir","progressive_bpw");
    }
    if(!keys.slice(0,18).every(k=>field(n,k)))return;
    for(const k of keys){
        const w=field(n,k);if(!w)continue;
        visibleWhen(n,k,false);
        if(w.inputEl)w.inputEl.style.display="none";
        if(k==="extra_options"&&w.options?.getHeight){
            w.options.getHeight=()=>0;w.options.getMinHeight=()=>0;w.options.getMaxHeight=()=>0;
        }
    }
    const {box,root,el,host}=panel(n,"dapao-tela-run",565);
    const sheet=document.createElement("style");
    sheet.textContent=[
        "section{gap:8px;padding:12px 14px;color-scheme:dark}.grid{display:grid;gap:8px 12px;align-items:center;min-width:0}",
        ".seedrow{grid-template-columns:minmax(165px,1fr) auto auto auto auto;gap:7px;align-items:center}.seedrow button{font-size:13px;min-height:32px;padding:4px 7px;white-space:nowrap}.seedrow button[aria-pressed=true]{color:#0b2834;background:#58cee1;border-color:#80dbea;font-weight:600}.hint{white-space:nowrap}.modelLabel label{flex:1;min-width:0}",
        ".two{grid-template-columns:repeat(2,minmax(0,1fr))}.four{grid-template-columns:repeat(4,minmax(0,1fr))}",
        ".three{grid-template-columns:1.13fr 1fr .88fr}.two label{display:grid;grid-template-columns:76px minmax(0,1fr);gap:6px}",
        "input,select{height:32px;min-height:32px;padding:3px 6px;font:13px/1.3 'Microsoft YaHei UI',sans-serif;width:100%;min-width:0;text-overflow:ellipsis}",
        "label,.row{font-size:13px;color:#c3d4df;gap:7px;white-space:nowrap;min-width:0}input:invalid{border-color:#f9ac73}",
        ".preview,.live{background:#1b303e;color:#87e5f3;padding:6px 9px;border-radius:6px;font-size:13px;line-height:1.45;overflow-wrap:anywhere}",
        ".live{position:relative;display:grid;grid-template-columns:auto 1fr;column-gap:13px;align-items:center}.live progress{position:absolute;bottom:0;width:100%;height:3px;border:0;appearance:none;background:#283f4c;accent-color:#63bfd3}.live progress::-webkit-progress-bar{background:#283f4c}.live progress::-webkit-progress-value{background:#63bfd3}.live small{font-size:12px;overflow-wrap:anywhere}",
        ".bad{color:#ffb77f}.live strong{font-size:14px}.wide{grid-template-columns:1fr auto auto}.opts{grid-template-columns:1fr 1fr .9fr}",
        "select option{background:#203341}.hint{color:#a9c2d2;font-size:12px}button[role=switch]{white-space:nowrap;font-size:13px}",
        ".slot{display:flex;justify-content:space-between;gap:8px;align-items:center}.slot .hint{flex:1;text-align:right}",
        ".lora{grid-template-columns:1.36fr 1fr .76fr}.accel{grid-template-columns:.78fr .83fr 1fr 1.1fr}"
    ].join("");
    root.append(sheet);
    const select=(k,name)=>'<label>'+name+'<select data-k="'+k+'" aria-label="'+name+'"></select></label>';
    const number=(k,name,min,max,step)=>'<label>'+name+'<input type="number" data-k="'+k+'" aria-label="'+name+'" min="'+min+'" max="'+max+'" step="'+step+'"></label>';
    const toggle=(k,name)=>'<button type="button" role="switch" data-k="'+k+'" aria-label="'+name+'">'+name+'</button>';
    const grid=(style,...cells)=>'<div class="grid '+style+'">'+cells.join("")+'</div>';
    box.innerHTML=grid("two",select("ratio","画面比例"),select("resolution","分辨率"))+
        grid("four",number("width","宽度",128,2048,16),number("height","高度",128,2048,16),number("seconds","时长（秒）",1,30,.5),select("fps","帧率"))+
        '<div class="preview"></div>'+
        grid("seedrow",number("seed","随机种子",0,4294967295,1),
            '<button type="button" data-seed="new">随机一次并固定</button>',
            '<button type="button" data-seed="random">每次随机</button>',
            '<button type="button" data-seed="fixed">固定种子</button>',
            '<button type="button" data-seed="last">用上次种子</button>')+
        grid("accel",toggle("use_lora","加速 LoRA"),select("steps","采样步数"),toggle("spark_enabled","Spark 加速"),number("spark_topk","保留比例",.05,.95,.05))+
        grid("opts",select("vram_mode","显存模式"),'<span class="hint speed"></span>','<div class="slot">'+toggle("auto_release","自动释放显存")+'<small class="auto">完成后自动释放显存</small></div>')+
        '<hr>'+
        select("checkpoint","主模型")+select("text_encoder","文本编码器")+
        grid("two",select("vae","图像 VAE"),select("audio_decoder","音频 VAE"))+
        select("turbo_vae","视频解码器")+
        grid("wide",select("lora","加速 LoRA 文件"),number("lora_strength","强度",0,2,.05))+
        '<div class="live"><strong>等待运行</strong><small></small><progress aria-label="采样完成步数" hidden></progress></div>';
    const ui=k=>el('[data-k="'+k+'"]'),val=k=>get(n,k);
    const ratios=["16:9","9:16","1:1","4:3","3:4","3:2","2:3","4:5","5:4","2:1","1:2","21:9","9:21"];
    const resList=[256,320,384,432,480,512,576,640,720,768,864,960,1088];
    const megapixels=[.1,.2,.25,.3,.4,.5,.6,.75,.8,1,1.2,1.5,2];
    const ratio=ui("ratio"),resolution=ui("resolution");
    for(const item of ratios)ratio.add(new Option(item,item));
    ratio.add(new Option("自定义","custom"));
    for(const v of resList)resolution.add(new Option("短边 "+v+"P",String(v)));
    for(const mp of megapixels)resolution.add(new Option(mp+" 百万像素","mp"+mp));
    resolution.add(new Option("自定义宽高","custom"));
    const choices=(k,values,fn=x=>x)=>{
        for(const v of values)ui(k).add(new Option(fn(v),String(v)));
    };
    for(const k of ["vram_mode","checkpoint","text_encoder","vae","audio_decoder","turbo_vae","lora"]){
        choices(k,field(n,k).options.values,v=>{
            if(original&&k==="vram_mode")return ({"Auto (Detect GPU)":"自动检测","8-12 GB (Ultra Low VRAM)":"8–12 GB · 超低显存",
                "16 GB (Low VRAM)":"16 GB · 低显存","24 GB (Balanced)":"24 GB · 均衡","32 GB (Fast)":"32 GB · 快速","Manual":"手动设置"})[v]||v;
            if(k!=="lora")return v;
            if(/dmd2_v3_4-6step/i.test(v))return "V3 推荐 · "+v;
            if(/dmd2_v4_4-6step/i.test(v))return "V4 实验版 · "+v;
            return v;
        });
    }
    choices("fps",[12.5,25],v=>v+" fps");
    choices("steps",[4,5,6,7,8,9,10,12,16,20,24,30],v=>v+" 步");
    const other=document.createElement("optgroup");other.label="其他步数";
    for(let i=1;i<=100;i++)if(!Array.from(ui("steps").options).some(o=>o.value===String(i)))other.append(new Option(i+" 步",String(i)));
    ui("steps").append(other);
    const sides=()=>[Number(val("width")),Number(val("height"))];
    const align=x=>Math.max(128,Math.min(2048,Math.round(x/16)*16));
    const state=()=>n.properties?.dapao_size;
    const storeSize=()=>{n.properties.dapao_size={ratio:ratio.value,res:resolution.value,wh:sides().join("x")};};
    function restoreSize(){
        const [w,h]=sides(),saved=state();
        if(saved?.wh===w+"x"+h){
            if(!Array.from(resolution.options).some(o=>o.value===saved.res))resolution.add(new Option("短边 "+saved.res+"P",saved.res));
            ratio.value=saved.ratio;resolution.value=saved.res;return;
        }
        ratio.value=ratios.find(v=>{
            const [x,y]=v.split(":").map(Number);
            return w>h?align(h*x/y)===w:align(w*y/x)===h;
        })||"custom";
        resolution.value=resList.includes(Math.min(w,h))?String(Math.min(w,h)):"custom";
    }
    function resize(){
        if(resolution.value==="custom"){storeSize();return;}
        const [x,y]=ratio.value==="custom"?sides():ratio.value.split(":").map(Number);
        const size=resolution.value;
        if(original&&size==="512"&&["9:16","16:9"].includes(ratio.value)){
            const portrait=ratio.value==="9:16";
            edit(n,"width",portrait?512:896);edit(n,"height",portrait?896:512);
            storeSize();draw(true);refreshMedia();return;
        }
        const s=size.startsWith("mp")?Math.sqrt(Number(size.slice(2))*1e6/(x*y)):Number(size)/Math.min(x,y);
        if(Math.max(x*s,y*s)>2056||Math.min(x*s,y*s)<120){
            restoreSize();el(".preview").textContent="这个比例和档位超出 128–2048 像素范围，请换小一点的档位或自定义宽高。";return;
        }
        edit(n,"width",align(x*s));edit(n,"height",align(y*s));
        storeSize();draw(true);refreshMedia();
    }
    ratio.onchange=()=>{
        if(ratio.value==="custom"){resolution.value="custom";storeSize();ui("width").focus();return;}
        if(resolution.value==="custom"){
            const short=String(Math.min(...sides()));
            if(!Array.from(resolution.options).some(o=>o.value===short))resolution.add(new Option("短边 "+short+"P",short));
            resolution.value=short;
        }
        resize();
    };
    resolution.onchange=()=>{if(resolution.value==="custom"){ratio.value="custom";storeSize();ui("width").focus();}else resize();};
    let signature="",status="",lastSeed=Number.isInteger(n.properties?.dapao_last_seed)?n.properties.dapao_last_seed:null,active=false,lastID="";
    let currentShot="";
    function message(title,detail,completed=0,total=0){
        const meter=el(".live progress");
        meter.hidden=!(total>0);
        if(!meter.hidden){meter.max=total;meter.value=completed;}
        el(".live strong").textContent=(active&&currentShot?currentShot+" · ":"")+title;el(".live small").textContent=detail;
    }
    function downstream(type,node){
        return n.graph?._nodes?.find(x=>x.type===type&&upstream(x,"video")===node);
    }
    const branch=()=>n.graph?._nodes?.find(x=>x.type===(original?QREF:REFINE)&&upstream(x,"source")===n);
    const enabled=()=>branch()?.mode===0&&(!original||Number(val("fps"))===12.5);
    const locked=()=>val("control_after_generate")==="fixed";
    function draw(force=false){
        const target=branch();
        if(target)syncOutput(target);
        let cutting=false;
        try{cutting=JSON.parse(val("assets")||"{}").page==="shots";}catch{}
        const sig=JSON.stringify([cutting,enabled(),get(target,"output_size"),...keys.map(k=>[val(k),wired(n,k)])]);
        if(!force&&sig===signature)return;
        signature=sig;
        restoreSize();
        const [w,h]=sides(),fps=Number(val("fps")),sec=Number(val("seconds")),req=Math.ceil(sec*fps-1e-6);
        const frames=original&&fps===12.5?1+4*Math.ceil((req-1)/4):cutting?req:fps===12.5?Math.min(373,1+4*Math.round((sec*fps-1)/4)):2+4*Math.ceil((req-2)/4);
        el(".preview").textContent=w+" × "+h+"　·　"+(w*h/1e6).toFixed(3)+" MP　·　"+fps+" 帧/秒　·　"+frames+" 帧　·　预计 "+(frames/fps).toFixed(2)+" 秒";
        for(const e of box.querySelectorAll("[data-k]")){
            const k=e.dataset.k;
            if(!field(n,k))continue;
            const current=val(k);
            e.disabled=!!wired(n,k);
            if(e.tagName==="BUTTON"){
                const on=k==="control_after_generate"?locked():!!current;
                e.setAttribute("aria-checked",String(on));e.title=on?"已开启":"已关闭";
            }else if(root.activeElement!==e||e.tagName==="SELECT"){
                if(e.tagName==="SELECT"&&!Array.from(e.options).some(o=>o.value===String(current))){
                    e.add(new Option("缺少 "+current,String(current)));
                }
                e.value=String(current);
                e.title=String(current);
            }
        }
        for(const b of box.querySelectorAll("[data-seed]")){
            const action=b.dataset.seed;
            b.disabled=!!wired(n,"seed")||(action==="last"&&lastSeed==null);
            if(action==="last")b.title=lastSeed==null?"生成视频后可用":"恢复种子 "+lastSeed+" 并固定";
            if(action==="fixed"||action==="random")b.setAttribute("aria-pressed",String(action==="fixed"?locked():!locked()));
        }
        ui("lora").disabled=ui("lora_strength").disabled=!val("use_lora");
        ui("spark_topk").disabled=!val("spark_enabled");
        ui("auto_release").hidden=original||fps===12.5;el(".auto").hidden=!original&&fps!==12.5;
        if(original){
            ui("auto_release").style.display="none";
            el(".auto").textContent=val("vram_mode")==="Manual"?"缓存量在高级设置调整":"由原版管理显存";
        }
        const sparkTip="Spark 让每一步优先计算相关画面块。默认 0.25，约保留四分之一的画面块参与比较。调高会增加计算量，帧数和分辨率不变。";
        ui("spark_enabled").title=(val("spark_enabled")?"已开启。":"已关闭，保留比例不生效。")+sparkTip;
        ui("spark_topk").title=ui("spark_topk").parentElement.title=ui("spark_enabled").title;
        el(".speed").textContent=loraHint(val("use_lora"),val("lora"),val("steps"));
        const current=JSON.stringify([sides(),fps,sec,get(target,"output_size"),val("seed"),val("steps"),val("use_lora"),val("spark_enabled"),val("prompt"),val("assets"),enabled()]);
        if(!active&&current!==status){
            status=current;
            if(original&&fps===25)message("25 帧直出","只保存原片。要做原生精修，请在生成前选 12.5 帧/秒。");
            else message(enabled()?"精修已开启":"精修已关闭",enabled()?
                "一次运行生成原片并精修。种子和输入不变，直接复用原片精修。":
                "本次只保存原片。选中精修节点按 Ctrl+B 开启精修。");
        }
    }
    for(const b of box.querySelectorAll("[data-seed]"))b.onclick=()=>{
        const action=b.dataset.seed;
        if(action==="last"&&lastSeed==null)return;
        if(action==="new"){
            let value=val("seed");
            do{value=crypto.getRandomValues(new Uint32Array(1))[0];}while(value===val("seed"));
            edit(n,"seed",value);
        }else if(action==="last")edit(n,"seed",lastSeed);
        edit(n,"control_after_generate",action==="random"?"randomize":"fixed");
        draw(true);
    };
    for(const e of box.querySelectorAll("[data-k]")){
        const k=e.dataset.k;
        if(k==="ratio"||k==="resolution")continue;
        if(e.tagName==="BUTTON"){
            e.onclick=()=>{
                if(k==="control_after_generate"&&!locked()&&lastSeed!=null)edit(n,"seed",lastSeed);
                edit(n,k,k==="control_after_generate"?(locked()?"randomize":"fixed"):!val(k));draw(true);
            };
        }else{
            const manual=k==="width"||k==="height";
            const set=()=>{
                if(e.type==="number"&&(!e.value||!e.checkValidity()))return;
                if(k==="seed"&&!locked())edit(n,"control_after_generate","fixed");
                const numeric=typeof val(k)==="number";
                edit(n,k,numeric?Number(e.value):e.value);
                if(manual){ratio.value=resolution.value="custom";storeSize();}
                draw(true);refreshMedia();
            };
            if(e.type==="number"){
                e.oninput=set;
                e.onblur=()=>{
                    if(e.value&&manual&&!e.checkValidity()){e.value=align(Number(e.value));set();}
                    e.value=val(k);
                };
                e.onkeydown=ev=>{if(ev.key==="Enter")e.blur();};
            }else e.onchange=set;
        }
    }
    const listeners=[];
    function listen(type,handle){const fn=e=>handle(e.detail||{});listeners.push([type,fn]);api.addEventListener(type,fn);}
    const same=(a,b)=>a!=null&&b!=null&&String(a)===String(b);
    function ours(id){return same(id,n.id)||same(id,branch()?.id);}
    let phase="",timing=null,stepSince=0,stageSince=0,saveSince=0;
    const thisRun=ev=>!lastID||!ev.prompt_id||lastID===ev.prompt_id;
    const baseSave=()=>downstream("SaveVideo",n);
    const finalSave=()=>branch()?downstream("SaveVideo",branch()):null;
    const saveNode=()=>enabled()?finalSave()||baseSave():baseSave()||finalSave();
    function showTiming(){
        if(!active||!timing||phase!=="base")return;
        const {completed:i,total:n,last,elapsed}=timing;
        if(timing.phase!=="sample"||i===n){
            const text=timing.phase==="audio"?"正在处理声音":"正在解码视频";
            message(text,i===n?"已采样 "+i+"/"+n+" 步 · 最后一步 "+last.toFixed(2)+" 秒 · 采样共 "+elapsed.toFixed(1)+" 秒":"正在准备原片。");
            return;
        }
        const sec=Math.floor((performance.now()-stepSince)/1000);
        let detail="本步已用 "+sec+" 秒";
        if(i>0){
            const remaining=Math.round(elapsed/i*(n-i)-sec);
            detail+=" · 上一步 "+last.toFixed(2)+" 秒";
            if(remaining>0)detail+=" · 剩余采样约 "+remaining+" 秒";
        }
        message("采样第 "+(i+1)+"/"+n+" 步",detail+" · 已完成 "+Math.round(i/n*100)+"%",i,n);
    }
    listen("dapao.tela.stage",ev=>{
        if(!ours(ev.node))return;
        lastID=ev.prompt_id;active=true;phase=ev.stage;currentShot=ev.shot||"";timing=null;saveSince=0;stageSince=performance.now();
        const label={join:"正在合成各镜头",media:"正在检查素材和原片",base:"正在加载模型",refine:"正在精修原片"};
        message(label[phase],phase==="join"?"按切入时间保存画面和声音。":phase==="refine"?"已取得原片，正在处理画面。":phase==="media"?"检查缓存，按需编码素材和提示词。":"采样开始后显示每一步耗时。");
    });
    listen("dapao.tela.sampling",ev=>{
        if(!active||saveSince||phase!=="base"||!same(ev.node,n.id)||!thisRun(ev))return;
        if(!timing||timing.completed!==ev.completed)stepSince=performance.now();
        timing=ev;showTiming();
    });
    listen("progress",ev=>{
        if(!ours(ev.node)||!active||!thisRun(ev)||!ev.max||phase==="media"||saveSince||timing)return;
        if(original){
            const label=phase==="refine"?"正在精修":ev.max===40*Number(val("steps"))?"采样第 "+Math.min(Number(val("steps")),Math.floor(ev.value/40)+1)+"/"+val("steps")+" 步":"正在生成原片";
            message(label,Math.round(ev.value/ev.max*100)+"% · 本阶段 "+((performance.now()-stageSince)/1000).toFixed(1)+" 秒",ev.value,ev.max);
            return;
        }
        const done=ev.value>=ev.max;
        const detail=phase==="refine"&&ev.max===30?"已完成 "+ev.value+"/30 层":"进度 "+Math.round(100*ev.value/ev.max)+"%";
        message(phase==="refine"?"正在精修原片":"正在生成原片",done?"正在准备视频和声音。":detail);
    });
    listen("executing",id=>{
        if(!active||!same(id?.node??id,saveNode()?.id))return;
        saveSince=performance.now();timing=null;
        message("正在保存视频","等待 ComfyUI 写入文件。");
    });
    listen("executed",ev=>{
        const id=ev.display_node??ev.node;
        if(active&&!thisRun(ev))return;
        if(ours(id)){
            currentShot="";
            const k=ev.output?.stage?.[0];
            if(ev.output?.seed?.length){lastSeed=ev.output.seed[0];n.properties.dapao_last_seed=lastSeed;draw(true);}
            if(k==="refine")phase="refine";
            if(k==="reuse")phase="reuse";
            active=true;timing=null;
            const prefix=stageSince?"本阶段 "+((performance.now()-stageSince)/1000).toFixed(1)+" 秒 · ":"";
            const refining=(k==="reuse"||k==="base")&&enabled()&&!baseSave();
            message(k==="reuse"?"已复用原片":k==="refine"?"精修完成":"原片完成",prefix+(refining?"准备精修。":"正在准备保存。"));
        }
        if(same(id,baseSave()?.id)&&enabled()&&finalSave()){
            const raw=ev.output?.images?.[0];
            if(raw)message("原片已保存",raw.filename+" · 准备精修。");
            return;
        }
        if(!same(id,saveNode()?.id))return;
        const f=ev.output?.images?.[0];if(!f)return;
        active=false;timing=null;
        const saved=saveSince?" · 保存用时 "+((performance.now()-saveSince)/1000).toFixed(1)+" 秒":"";
        message(phase==="refine"?"精修已保存":"原片已保存","ComfyUI/output/"+[f.subfolder,f.filename].filter(Boolean).join("/").replaceAll("\\","/")+saved);
    });
    for(const type of ["execution_error","execution_interrupted"])listen(type,ev=>{
        if(active&&(!lastID||lastID===ev.prompt_id)){active=false;message(type==="execution_error"?"运行失败":"已停止","请查看 ComfyUI 任务信息。");}
    });
    const timer=setInterval(()=>{
        if(!host.isConnected)return;
        draw();
        if(active&&timing&&phase==="base"&&timing.phase==="sample")showTiming();
    },500);
    const previous=n.onRemoved;
    n.onRemoved=function(...args){
        clearInterval(timer);for(const [k,f]of listeners)api.removeEventListener(k,f);
        panels.delete(n);return previous?.apply(this,args);
    };
    panels.set(n,{host,draw});
    requestAnimationFrame(()=>draw(true));
}


// #24 uses ComfyUI's own mode. Only mute the extra SaveVideo when there is also an original saver.
const NATIVE="按模型比例（不裁边）", FULL_HD="短边 1080P";
const observedRefiners=new WeakSet();
function syncOutput(node){
    const studio=upstream(node,"source");
    if(studio?.type!==STUDIO&&studio?.type!==ORIGINAL)return;
    // Only the original sampler needs 12.5 fps. Preserve a manually bypassed branch.
    if(studio.type===ORIGINAL){
        const props=node.properties??={};
        if(Number(get(studio,"fps"))===25&&node.mode===0){
            props.dapao_qtip_direct=true;
            node.mode=4;
        }else if(Number(get(studio,"fps"))===12.5&&props.dapao_qtip_direct){
            delete props.dapao_qtip_direct;
            if(node.mode===4)node.mode=0;
        }
    }
    const skip=node.mode!==0;
    const all=node.graph?._nodes||[];
    const separate=all.some(x=>x.type==="SaveVideo"&&upstream(x,"video")===studio&&x.mode===0);
    for(const out of all){
        if(out.type!=="SaveVideo"||upstream(out,"video")!==node)continue;
        const props=out.properties??={};
        if(separate&&skip&&out.mode===0){
            props.dapao_refiner_bypass=true;
            out.mode=2;
            out.setDirtyCanvas?.(true,true);
        }else if(props.dapao_refiner_bypass&&(!separate||!skip)){
            delete props.dapao_refiner_bypass;
            if(out.mode===2)out.mode=0;
            out.setDirtyCanvas?.(true,true);
        }
    }
}
function observeMode(node){
    const own=Object.getOwnPropertyDescriptor(node,"mode");
    if(own&&!own.configurable)return;
    let p=node,desc;
    while(p&&!desc){desc=Object.getOwnPropertyDescriptor(p,"mode");p=Object.getPrototypeOf(p);}
    if(desc?.writable===false||desc?.get&&!desc?.set)return;
    let current=node.mode;
    Object.defineProperty(node,"mode",{
        enumerable:own?.enumerable??true,configurable:true,
        get(){return desc?.get?desc.get.call(this):current;},
        set(value){
            if(desc?.set)desc.set.call(this,value);
            current=value;
            syncOutput(this);
        }
    });
}
function evenRound(x){
    const f=Math.floor(x);
    return x-f===0.5?f+f%2:Math.round(x);
}
function refinePreview(node){
    const base=upstream(node,"source");
    const w=Number(get(base,"width")),h=Number(get(base,"height"));
    if(!w||!h||wired(base,"width")||wired(base,"height"))return ["原片尺寸由上游输入决定","运行时核对输出尺寸"];
    const size=get(node,"output_size"), short=Math.min(w,h),long=Math.max(w,h);
    function scaled(n,isLong){
        const grid=isLong?[[15,7,112],[17,8,128]]:[[17,8,128],[15,7,112]];
        for(const [a,b,m]of grid)if(n%m===0)return n*a/b;
        return evenRound(n*17/128)*16;
    }
    let tw=scaled(w,w>h),th=scaled(h,h>w);
    let note="按模型比例放大，保留画面边缘";
    if(node.type===QREF){
        if(Number(get(base,"fps"))===25)return ["25 帧直出 · 只保存原片","原生精修需要 12.5 帧/秒的原片"];
        if(size==="宽高各 2 倍"){tw=w*2;th=h*2;note="宽高各放大 2 倍";}
        else if(size!==NATIVE&&Math.min(tw,th)===1088&&Math.max(tw,th)===1920){
            if(tw===1088)tw=1080;else th=1080;
            note="居中裁去两边各 4 像素";
        }
        return ["原片 "+w+"×"+h+"   →   精修 "+tw+"×"+th+"   ·   25 帧/秒",note];
    }
    if(size===FULL_HD){
        const edge=Math.abs(9*long-16*short)<=0.4*short?1920:2*evenRound(long*540/short);
        [tw,th]=w>=h?[edge,1080]:[1080,edge];
        note=edge===1920?"标准 1080P，自动匹配精修模型的输入尺寸":"按原图比例，短边 1080 像素";
        if(edge>4096)return ["长边超过 4096 像素","请选择按模型比例或宽高各 2 倍"];
    }else if(size==="宽高各 2 倍"){
        tw=w*2;th=h*2;note="宽度和高度各放大 2 倍";
    }else if(size==="自动"){
        if((tw===1920&&th===1088)||(th===1920&&tw===1088)||(short===720&&long===1280&&Number(get(base,"fps"))===25)){
            [tw,th]=w>=h?[1920,1080]:[1080,1920];
            note="标准 1080P，居中裁去对齐边缘";
        }
    }
    if(Math.min(tw,th)===720)return ["此档会得到 720P，容易重影","已停用，请换其他精修输出尺寸"];
    return ["原片 "+w+"×"+h+"   →   精修 "+tw+"×"+th+"   ·   25 帧/秒",note];
}
function mountRefiner(n){
    if(observedRefiners.has(n))return;
    observedRefiners.add(n);
    observeMode(n);
    n.addCustomWidget({
        name:"dapao_refine_size_note",type:"dapao_size_note",serialize:false,options:{serialize:false},
        computeSize(width){return [width,50];},
        draw(ctx,node,w,y){
            const [size,detail]=refinePreview(node);
            ctx.save();
            ctx.fillStyle="#1b303e";ctx.fillRect(12,y+2,w-24,47);
            ctx.textAlign="left";ctx.textBaseline="middle";
            ctx.font="bold 14px 'Microsoft YaHei UI',sans-serif";ctx.fillStyle="#85e4f2";
            ctx.fillText(size,24,y+16,w-45);
            ctx.font="12px 'Microsoft YaHei UI',sans-serif";ctx.fillStyle="#c5d9e2";
            ctx.fillText(node.mode===0?detail+"。强度常用 220，轻修可选 120。":"精修已关闭，只保存原片。",24,y+36,w-45);
            ctx.restore();
        }
    });
}
app.registerExtension({
    name:"dapao.tela.refiner.output",
    nodeCreated(n){if(isRefiner(n.comfyClass))mountRefiner(n);},
    loadedGraphNode(n){
        if(!isRefiner(n.comfyClass))return;
        mountRefiner(n);
        const w=field(n,"output_size");
        if(w?.value==="保留画面边缘")w.value=NATIVE;
        if(w?.value==="自动"&&upstream(n,"source")){
            w.value=refinePreview(n)[1].startsWith("标准 1080P")?FULL_HD:NATIVE;
        }
        syncOutput(n);
        if(n.size[1]<235)n.setSize?.([Math.max(420,n.size[0]),235]);
    },
    afterConfigureGraph(){
        for(const n of app.graph?._nodes||[])if(isRefiner(n.type))syncOutput(n);
    }
});
