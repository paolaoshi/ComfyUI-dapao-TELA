"""Staged MAGI-2. Only the first pass ever sees the diffusion sampler or the original assets."""
from __future__ import annotations
import datetime, hashlib, json, math, os, re, secrets, shutil, struct, subprocess, time
from pathlib import Path
import logging

DIRECT = "直接出片 · 原流程"
DRAFT = "① 生成底片 · 保留采样"
REFINE = "② 只做精修 · 复用底片"
SEQUENCE = "分段续拍 · 原生直出"
REJOIN = "只修接缝 · 复用分段"
MOVIE = "成片二阶 · 1080P"
STAGES = [DIRECT,DRAFT,REFINE,SEQUENCE,REJOIN,MOVIE]
FOLLOW = "跟随素材节点尺寸"
LAND = "横版 1080P · 16:9"
PORTRAIT = "竖版 1080P · 9:16"
LAND720 = "横版 720P · 16:9"
PORTRAIT720 = "竖版 720P · 9:16"
PRESETS = [FOLLOW,LAND,PORTRAIT]
AUTO = "自动 · 1080P 预设裁边"
TRAINED = "模型原生 · 保留边缘"
DOUBLE = "精确 2 倍"
HD = "标准 720P · 横竖自动"
SIZES = [AUTO,TRAINED,DOUBLE]
FHD = "短边 1080P"
CHOOSE = "先生成底片或选择历史记录"
DEFAULT_MODEL = "magi2_refiner_int8_convrot.safetensors"
DEFAULT_ADAPTER = "magi2_refiner_distill_1step_lora.safetensors"
IDENT = re.compile(r"[0-9]{8}_[0-9]{6}_[0-9]{3,4}x[0-9]{3,4}_s[0-9]{1,10}_[a-f0-9]{8}")
SUB = "MAGI-2/Refiner"
LOG = logging.getLogger("dapao-TELA")
BASE="base"
FINISH="finish"


def file_hash(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def _home():
    from .magi2 import _service_dir
    return _service_dir()


def draft_spec(preset,w,h,seconds):
    if preset in (LAND720,PORTRAIT720):raise ValueError("720P 精修容易出现拖影，已停用。请改用原生直出或分段续拍。")
    if preset not in PRESETS or type(seconds) not in (int,float) or not 1<=seconds<=30:
        raise ValueError("请检查底片尺寸和时长。")
    w,h={LAND:(896,512),PORTRAIT:(512,896)}.get(preset,(w,h))
    if any(type(n) is not int or n%16 or not 128<=n<=2048 for n in [w,h]):
        raise ValueError("底片宽高需为 128 至 2048 范围内的 16 倍数。")
    frames=min(373,1+4*math.floor((seconds*12.5-1)/4+0.5))  # 377 frames exceed the 30 s limit
    if (w//16)*(h//16)*((frames-1)//4+1)>262143:
        raise ValueError("这次底片超过引擎上限，请减少时长或画面大小。")
    return w,h,frames


def refiner_grid(w,h,method,internal):
    """Explicit 1080 output must not force the Refiner to learn an arbitrary zoom.
    Invert its training ratios on a 16-pixel grid. The known 1920x1088 grid
    uses exactly 896x512, including when the original was 848x480 or 1280x720.
    """
    if method!=FHD:
        return w,h
    def source_side(n):
        if n==1920:
            return 896
        return 16*round(n/34)
    return tuple(source_side(n) for n in internal)


def dimensions(w,h,method):
    if method==FHD:
        # Use the trained grid for 16:9 and 9:16. Other ratios retain their shape.
        short,long=sorted((w,h))
        edge=1920 if abs(9*long-16*short)<=0.4*short else 2*round(long*540/short)
        if edge>4096:
            raise ValueError("长边超过 4096 像素。请改用按模型比例精修，已保留原片。")
        visible=(edge,1080) if w>=h else (1080,edge)
        internal=tuple((size+15)//16*16 for size in visible)
        return internal,visible
    if method==HD:raise ValueError("720P 精修已停用。请选择其他精修尺寸。")
    if method not in SIZES:raise ValueError("请选择有效的精修尺寸。")
    def side(n,long):
        for a,b,m in (((15,7,112),(17,8,128)) if long else ((17,8,128),(15,7,112))):
            if n%m==0:return n*a//b
        return round(n*17/8/16)*16
    internal=(w*2,h*2) if method==DOUBLE else (side(w,w>h),side(h,h>w))
    visible=internal
    if method==AUTO:
        visible={(1920,1088):(1920,1080),(1088,1920):(1080,1920)}.get(internal,internal)
    if min(visible)==720:raise ValueError("这个尺寸的短边会是 720P，精修易重影。请选短边 1080P 或关闭精修。")
    return internal,visible


def _matches(value,n,slot):
    return (isinstance(value,(list,tuple)) and len(value)==2 and str(value[0])==str(n)
            and value[1]==slot)


def make_stage(graph,owner,phase,preset,vram,lora):
    """Check the gated wiring before author outputs can be scheduled."""
    if phase not in (DRAFT,REFINE,SEQUENCE,REJOIN,MOVIE) or preset not in PRESETS:
        raise ValueError("请选择有效的两阶段模式和底片比例。")
    if not isinstance(graph,dict):raise ValueError("请加载 MAGI-2 TELA 专用画布。")
    nodes=[(k,x["inputs"]) for k,x in graph.items() if x.get("class_type")=="DapaoTelaMagi2Media"
           and _matches(x.get("inputs",{}).get("server"),owner,0)]
    if len(nodes)!=1:raise ValueError("两阶段模式需要将一个智能素材节点连接到自动启动节点。")
    mid,media=nodes[0]
    finish=[x for x in graph.values() if x.get("class_type")=="DapaoTelaMagi2Refiner"
            and _matches(x.get("inputs",{}).get("options"),mid,1)]
    if len(finish)!=1:
        raise ValueError("请把智能素材的高级选项接入一个续拍与精修工作台，并运行整张图。旧图可选「直接出片」。")
    render=[x["inputs"] for x in graph.values() if x.get("class_type")=="TelaVideoRender"
            and _matches(x.get("inputs",{}).get("server"),owner,0)]
    if any(not all(_matches(node.get(k),mid,i) for k,i in (("advanced",1),("prompt",2),("size",3),("frames",4))) for node in render):
        raise ValueError("生成节点的提示词、尺寸、帧数和高级选项须来自同一个智能素材节点。")
    if phase==MOVIE:return {"phase":"movie"}
    if phase==REJOIN:return {"phase":"rejoin"}
    if phase==REFINE:return {"phase":FINISH}
    if len(render)!=1:
        raise ValueError("生成底片时请保留作者的视频生成节点，用于读取种子和步数，运行整张工作流。")
    opt=render[0]
    seed,steps=opt.get("seed"),opt.get("steps",0)
    if type(seed) is not int or not -1<=seed<=0xFFFFFFFF or type(steps) is not int or not 0<=steps<=100:
        raise ValueError("底片请在生成节点直接选择种子和步数，暂不支持从外部动态传入。")
    if opt.get("audio")!="generate" or any(opt.get(k) for k in (
        "model","quant","cfg","prompt_neg","seconds","control_video_path","remake","pins","keyframe_until",
        "first_frame","last_frame","refs","inpaint","control_image","window_frames","window_overlap",
        "window_blend","window_rope","decode_tensors","pix_fmt")) or opt.get("crf",-1)!=-1:
        raise ValueError("底片请使用作者节点默认设置，音频选 generate，seconds 保持 0。特殊参数请用直接出片。")
    if seed<0:seed=secrets.randbits(32)
    return {"phase":"segments" if phase==SEQUENCE else BASE,"seed":seed,"steps":steps or (6 if lora else 16),"preset":preset,
            "vram_mode":vram,"use_lora":lora}


def block_render(job,receipt):
    from comfy_execution.graph import ExecutionBlocker
    stop=ExecutionBlocker(None)
    return stop,{"dapao_stage":job},stop,stop,stop,receipt


def base_options(opts):
    allowed={"spark","spark-topk","sampler","shift","extra_options"}
    unknown=set(opts)-allowed
    if unknown or opts.get("sampler","") not in ("","euler"):
        raise ValueError("底片使用 Euler 和 Spark。请清空不兼容的高级选项或改用直接出片。")
    if any(not re.fullmatch(r"(?:fps=12\.5|reference-id=[0-9a-f]{64})",a) for a in opts.get("extra_options",[])):
        raise ValueError("底片不支持额外命令行参数，请清空 #14 的 extra_options。")
    spark=opts.get("spark") or "on"
    ratio=float(opts.get("spark-topk",.25))
    shift=opts.get("shift","")
    if spark not in ("on","off") or not 0<ratio<=1 or (shift and not re.fullmatch(r"\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?",shift)):
        raise ValueError("请核对 Spark 设置与采样偏移。")
    return dict(spark=spark,ratio=ratio,shift=shift)


def _cache(home):return home/"refiner_cache"


def available(home):
    folder=_cache(home)
    if not folder.is_dir():return []
    return sorted((f.name for f in folder.iterdir() if IDENT.fullmatch(f.name) and
                   (f/"take.json").is_file() and (f/"source.safetensors").is_file()),reverse=True)


def _models(adapter):
    import folder_paths
    name=DEFAULT_ADAPTER if adapter else DEFAULT_MODEL
    found={}
    group="loras" if adapter else "diffusion_models"
    for prefix in folder_paths.get_folder_paths(group):
        folder=Path(prefix)
        for sub in (folder,folder/"magi2_refiner"):
            if not sub.is_dir():continue
            for f in sub.glob("*.safetensors"):
                key=f.name.lower()
                if "refiner" in key and ("lora" in key or "1step" in key)==adapter and f.is_file():
                    found.setdefault(f.name,f.resolve())
    return dict(sorted(found.items(),key=lambda row:(row[0]!=name,row[0].casefold())))


def options(cls):
    def choices(adapter):
        try:return list(_models(adapter)) or [DEFAULT_ADAPTER if adapter else DEFAULT_MODEL]
        except Exception:return [DEFAULT_ADAPTER if adapter else DEFAULT_MODEL]
    try:
        from .movie import catalog
        history=catalog()
    except Exception:history=[]
    try:takes=available(_home())
    except Exception:takes=[]
    return {"required":{"options":("TELA_OPTS",{"tooltip":"从智能素材节点的高级选项接入。"}),
        "take":([CHOOSE]+takes,{"default":CHOOSE,"display_name":"精修哪条底片"}),
        "strength":("INT",{"default":220,"min":1,"max":600,"step":1,"display_name":"重绘强度",
                       "tooltip":"220 为训练值，120 更接近原片。复用同一底片可多次调整。"}),
        "output_size":(SIZES,{"default":AUTO,"display_name":"精修尺寸",
                         "tooltip":"自动仅对 1920×1088 或 1088×1920 对称裁去 8 像素。其他比例保持模型训练尺寸。720P 精修易产生重影，已停用。请用 #18 分段续拍或直接出片。"}),
        "refiner_model":(choices(False),{"display_name":"Refiner 模型"}),
        "adapter":(choices(True),{"display_name":"一步精修 LoRA"})},
        "optional":{"episode":(["先分段生成或选择历史任务"]+history,{"display_name":"续拍来源 · 接缝和二阶",
            "tooltip":"选择已有续拍。原片用日期编号，包含 cut 的是手动重合成版。二阶固定为 1080P，沿用所选片的声音。"})}}


def take_record(home,take,verify=True):
    if not isinstance(take,str) or not IDENT.fullmatch(take):
        raise ValueError("还没有选中底片。先生成底片或选择一条有效的历史底片，不会自动重跑。")
    root=_cache(home).resolve()
    p=root/take
    if p.resolve()!=p or not (p/"take.json").is_file() or (p/"take.json").resolve().parent!=p:
        raise ValueError("底片缓存缺失，请刷新后选择其他记录。")
    from .runtime_manager import read
    meta=read(p/"take.json")
    if meta.get("version")!=1 or meta.get("id")!=take or meta.get("fps")!=12.5 or meta.get("preview")!=take+"_base.mp4":
        raise ValueError("无法读取该版本的底片缓存。")
    for name in ("source.safetensors","condition.bin","base.mp4"):
        f=p/name
        if not f.is_file() or f.resolve().parent!=p or (verify and file_hash(f)!=meta["files"][name]):
            raise ValueError("底片缓存不完整或校验失败，请重新选择。不会重跑主模型。")
    return p,meta


def output_dir():
    import folder_paths
    folder=Path(folder_paths.get_output_directory())/SUB
    folder.mkdir(parents=True,exist_ok=True)
    return folder


def command_child(cmd,cwd,env,logfile,total):
    """Interruptible child; keep FFmpeg, compiler and CUDA out of the web process."""
    import comfy.model_management as mm
    import comfy.utils
    bar=comfy.utils.ProgressBar(total)
    with logfile.open("w",encoding="utf8") as log:
        proc=subprocess.Popen(cmd,cwd=cwd,env=env,stdin=subprocess.DEVNULL,stdout=log,
                              stderr=subprocess.STDOUT,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        pos=0
        try:
            while proc.poll() is None:
                mm.throw_exception_if_processing_interrupted()
                time.sleep(.32)
                with logfile.open(encoding="utf8",errors="replace") as lines:
                    lines.seek(pos)
                    for line in lines:
                        match=re.search(r"(?:step |layer )(\d+)\s*/\s*\d+",line)
                        if match:bar.update_absolute(int(match[1]),total)
                    pos=lines.tell()
        except BaseException:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(12)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(8)
            raise
    if proc.returncode:
        msg=logfile.read_text("utf8",errors="replace").strip()[-1100:]
        raise RuntimeError(f"本地 TELA 阶段执行失败，日志 {logfile}\n{msg}")
    bar.update_absolute(total,total)


def _room(folder,free_gib):
    if shutil.disk_usage(folder).free<free_gib*2**30:
        raise RuntimeError(f"空间不足，需为生成缓存预留至少 {free_gib} GiB。")


def _available(home):
    from . import runtime_manager as mgr
    if mgr.listening(mgr.PORT):
        record=mgr.read(home/"service.json")
        current=mgr.read(home/"active_runtime.json")["active"]
        health=mgr.health(mgr.PORT,record["pid"],mgr.bin_dir(home,current["name"])/"tela.exe")
        mgr.idle_required(health)
        if health.get("vram_loaded"):
            raise RuntimeError("TELA 还有常驻模型。请先用原释放节点清空显存，再执行两阶段任务。")
    import comfy.model_management as mm
    mm.unload_all_models()
    mm.soft_empty_cache()
    return mgr.free_vram_mib()


def _run_worker(home,run,task,env):
    from . import runtime_manager as mgr
    py=home.parent/"MAGI2_runtime"/"py313"/"python.exe"
    if not py.is_file():raise RuntimeError("缺少 MAGI-2 的独立解码环境，请先安装本机适配版。")
    mgr.write(run/"task.json",task)
    for k in ("PYTHONHOME","PYTHONPATH","PYTHONEXECUTABLE","PYTHON_EXECUTABLE","VIRTUAL_ENV"):
        env.pop(k,None)
    env.update(HF_HUB_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",TORCH_COMPILE_DISABLE="1",PYTHONIOENCODING="utf-8")
    cmd=[str(py),"-I","-B","-u","-X","utf8=0",str(Path(__file__).with_name("refine_worker.py")),str(run)]
    command_child(cmd,home,env,run/"worker.log",30 if task["refine"] else 1)
    result=mgr.read(run/"result.json")
    if not (run/"result.mp4").is_file():raise RuntimeError("未找到精修输出。")
    return result


def _publish(src,name):
    out=output_dir()/name
    with src.open("rb") as i,out.open("xb") as o:shutil.copyfileobj(i,o,2**20)
    if file_hash(src)!=file_hash(out):raise RuntimeError("保存视频校验失败。")
    return out


def draft(job,home,timing=None):
    from . import runtime_manager as mgr
    key=job["key"]
    if not re.fullmatch("[0-9a-f]{64}",key):raise ValueError("输入条件编号无效。")
    f=home/"conditions"/(key+".bin")
    if not f.is_file() or file_hash(f)!=key:raise RuntimeError("本次素材编码不可用。")
    active=mgr.read(home/"active_runtime.json")["active"]
    exe=mgr.bin_dir(home,active["name"])
    if (active.get("reference_format")!=2 or active.get("abi")!=5 or active.get("sha256")!=mgr._R2_FILES
            or mgr.fingerprint(exe)!=mgr._R2_FILES):
        raise RuntimeError("保留底片需要已验证的 R2 采样数据导出支持。其他版本仍可走直接出片。")
    free=_available(home)
    opts,env=mgr.paths(home,without_lora=not job["use_lora"],**({"model_overrides":job["models"]} if job.get("models") else {}))
    budget=opts[opts.index("--vram-budget")+1]
    if job["vram_mode"]=="自动" and budget.lower()=="2gb":
        budget=mgr.task_budget(free,job["rows"]) or budget
    elif job["vram_mode"]=="低显存":budget="1gb"
    elif job["vram_mode"]=="高显存":budget=mgr.high_budget(free)
    for k,v in (("--fps","12.5"),("--steps",str(job["steps"])),("--vram-budget",budget),
                ("--spark",job["spark"]),("--spark-topk",str(job["ratio"]))):
        opts[opts.index(k)+1]=v
    w,h,n=job["width"],job["height"],job["frames"]
    if job["shift"]:opts.extend(["--shift",job["shift"]])
    if job["has_condition"]:opts.extend(["--reference-id",key])
    take=datetime.datetime.now().strftime("%Y%m%d_%H%M%S")+f"_{w}x{h}_s{job['seed']}_{secrets.token_hex(4)}"
    folder=_cache(home)/take
    folder.mkdir(exist_ok=False,parents=True)
    _room(folder,3)
    shutil.copyfile(f,folder/"condition.bin")
    prompt=job["prompt"]
    if len(prompt)>16000:raise ValueError("底片提示词超过 Windows 命令行安全长度，请缩短到 16000 字符以内。")
    sample=folder/"source.safetensors"
    cmd=[str(exe/"tela.exe"),"render","--offline","--models",str(home/"models"),*opts,
         "--size",f"{w}x{h}","--frames",str(n),"--seed",str(job["seed"]),"--prompt",prompt,"-o",str(sample)]
    LOG.info("[dapao-TELA] 底片 %s %s 帧 12.5 fps budget=%s",take,n,budget)
    started=time.monotonic()
    from contextlib import nullcontext
    log=folder/"sampler.log"
    with timing.watch(log,new_file=True) if timing else nullcontext():
        command_child(cmd,home,env,log,job["steps"])
    elapsed=time.monotonic()-started
    if not sample.is_file():raise RuntimeError("引擎未保留采样数据。")
    meta=dict(version=1,id=take,seed=job["seed"],width=w,height=h,frames=n,fps=12.5,
              preset=job["preset"],steps=job["steps"],key=key,weight_budget=budget,model_files=job.get("models",{}),audio_decoder=job.get("audio_decoder","ear_vae"),
              lora="--lora" in opts,spark=job["spark"],spark_topk=job["ratio"],sample_s=round(elapsed,3),
              prompt_sha256=hashlib.sha256(prompt.encode("utf8")).hexdigest())
    mgr.write(folder/"base.json",meta)
    return decode_base(home,folder,meta,env)


def decode_base(home,folder,meta,env):
    from . import runtime_manager as mgr
    info=_run_worker(home,folder,dict(home=str(home),source=str(folder),base=meta,refine=False),env)
    dest=folder/"base.mp4"
    (folder/"result.mp4").replace(dest)
    out=_publish(dest,meta["id"]+"_base.mp4")
    meta.update(files={n:file_hash(folder/n) for n in ("source.safetensors","condition.bin","base.mp4")},
                preview=out.name,decode=info)
    mgr.write(folder/"take.json",meta)
    return out,meta,info


def finish(home,take,method,strength,model,adapter):
    from . import runtime_manager as mgr
    if type(strength) is not int or not 1<=strength<=600:raise ValueError("精修强度范围 1 到 600。")
    folder,meta=take_record(home,take)
    weights=_models(False).get(model);lora=_models(True).get(adapter)
    if not weights or not lora:
        raise FileNotFoundError("请选择已安装的 Refiner 模型和一步精修 LoRA。无需重新生成底片。")
    native,visible=dimensions(meta["width"],meta["height"],method)
    tokens=(native[0]//16)*(native[1]//16)*((meta["frames"]-1)//2+1)
    free=_available(home)
    # Reject oversize refinements before loading any weights. The worker also checks live CUDA free memory.
    if free is not None and free < 7600+math.ceil(tokens*13000/2**20):
        raise RuntimeError("精修余量不足。请先释放其他应用显存或选精确 2 倍，已保留底片。")
    _room(folder,3)
    preview=output_dir()/meta["preview"]
    if not preview.exists():_publish(folder/"base.mp4",meta["preview"])
    elif file_hash(preview)!=meta["files"]["base.mp4"]:
        raise ValueError("预览文件已被替换，请先将同名视频移出输出目录。原底片缓存仍保留。")
    name=f"{take}_R{strength}_{visible[0]}x{visible[1]}_{secrets.token_hex(3)}"
    run=folder/name
    run.mkdir(exist_ok=False)
    env=os.environ.copy()
    if (home/"auto_deps.json").is_file():env["TELA_FFMPEG"]=mgr.read(home/"auto_deps.json")["ffmpeg_exe"]
    task=dict(home=str(home),source=str(folder),base=meta,refine=True,internal=native,visible=visible,
              strength=strength,model=str(weights),adapter=str(lora))
    task["refine_grid"]=refiner_grid(meta["width"],meta["height"],method,native)
    LOG.info("[dapao-TELA] 精修输入 %s · 输出 %s · 强度 %s",task["refine_grid"],visible,strength)
    started=time.monotonic()
    info=_run_worker(home,run,task,env)
    out=output_dir()/(name+".mp4")
    if out.exists():raise FileExistsError(str(out))
    shutil.move(str(run/"result.mp4"),str(out))
    info["elapsed"]=round(time.monotonic()-started,3)
    mgr.write(run/"finish.json",dict(info,output=out.name,sha256=file_hash(out)))
    return out,meta,info


class DapaoTelaMagi2Refiner:
    CATEGORY="dapao-TELA"
    DESCRIPTION="续拍可直接预览整片与每一段。只修接缝复用历史分段，不重新采样。1080P 使用先底片、再精修。720P 精修已停用。"
    FUNCTION="process"
    OUTPUT_NODE=True
    RETURN_TYPES=("STRING",)
    RETURN_NAMES=("保存路径",)
    INPUT_TYPES=classmethod(options)

    @classmethod
    def IS_CHANGED(cls,**kwargs):return float("nan")

    @classmethod
    def VALIDATE_INPUTS(cls,take,refiner_model,adapter,episode=None):
        # Validate against the current disk at execution only on the active branch.
        return True if all(isinstance(v,str) for v in (take,refiner_model,adapter)) else "底片或精修权重选择无效。"

    def process(self,options,take,strength,output_size,refiner_model,adapter,episode=None):
        from .runtime_manager import lock
        job=options.get("dapao_stage")
        if not job:return {"ui":{"stage":["direct"]},"result":("",)}
        if job["phase"]=="movie":
            from .movie import finish as master_movie
            return master_movie(_home(),episode,strength,refiner_model,adapter)
        if job["phase"]=="rejoin":
            from .seams import repair
            from .movie import group_for
            return repair(_home(),group_for(episode),job["seam_frames"])
        if job["phase"]=="segments":
            from .segments import receipt
            return receipt(job)
        home=_home()
        start=time.monotonic()
        with lock(home):
            if job["phase"]==BASE:
                out,meta,info=draft(job,home)
                detail=f"已保存底片 {meta['width']}×{meta['height']} · 12.5 fps · 权重预算 {meta['weight_budget']}"
            elif job["phase"]==FINISH:
                out,meta,info=finish(home,take,output_size,strength,refiner_model,adapter)
                detail=f"精修 {strength} · {info['width']}×{info['height']} · 25 fps · 复用底片，未重新采样"
            else:raise ValueError("阶段无效。")
        elapsed=round(time.monotonic()-start,2)
        receipt=f"{detail} · {meta['frames']/12.5:.2f} 秒 · 本阶段 {elapsed} 秒 · 子进程已释放\n{out}"
        LOG.info("[dapao-TELA] %s",receipt)
        return {"ui":{"stage":[job["phase"]],"selected":[meta["id"]],"base":[meta["preview"]],
                      "filename":[out.name],"text":[receipt],"elapsed":[elapsed]},"result":(str(out),)}
