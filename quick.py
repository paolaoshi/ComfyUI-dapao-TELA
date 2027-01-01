"""A run generates an original. Repeating its inputs refines that exact original."""
from pathlib import Path
import datetime
import hashlib
import json
import logging
import os
import re
import secrets
import time

from . import magi2
from . import refinement as ref
from . import runtime_manager as mgr
from .render_progress import Sampling, managed_log

LOG = logging.getLogger("dapao-TELA")
KEY = re.compile("[0-9a-f]{64}")


class DapaoTelaMagi2Generate:
    CATEGORY = "dapao-TELA"
    DESCRIPTION = "设置种子、采样、加速和显存。种子与生成参数相同，再次运行只精修原视频。"
    FUNCTION = "settings"
    RETURN_TYPES = ("TELA_SERVER",)
    RETURN_NAMES = ("生成参数",)

    @classmethod
    def INPUT_TYPES(cls):
        shared = magi2.DapaoTelaMagi2AutoStart.INPUT_TYPES()["optional"]
        return {"required": {
            "seed": ("INT", {"default": 42, "min": 0, "max": 0xffffffff,
                             "control_after_generate": True, "display_name": "随机种子"}),
            "steps": ("INT", {"default": 6, "min": 1, "max": 100, "display_name": "采样步数"}),
            "use_lora": shared["use_lora"],
            "vram_mode": shared["vram_mode"],
            "auto_release": ("BOOLEAN", {"default": True, "display_name": "自动释放显存",
                "tooltip": "25 帧/秒可保留服务缓存。12.5 帧/秒和精修由独立进程执行，结束后自动释放。"}),
        }}

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def settings(self, seed, steps, use_lora, vram_mode, auto_release):
        if type(seed) is not int or not 0 <= seed <= 0xffffffff or type(steps) is not int or not 1 <= steps <= 100:
            raise ValueError("请检查随机种子和采样步数。")
        if vram_mode not in magi2._VRAM_MODES or not all(type(v) is bool for v in (auto_release, use_lora)):
            raise ValueError("请检查显存和加速参数。")
        # Nothing on the GPU until the referenced original is looked up.
        return ({"server_url":"http://127.0.0.1:8912", "dapao_stage":dict(
            phase="quick", seed=seed, steps=steps, use_lora=use_lora, vram_mode=vram_mode,
            auto_release=auto_release, preset=ref.FOLLOW)},)


def _hash(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode("utf8")).hexdigest()


def generation_id(home, plan, settings, first, guide, groups, first_override=None, guide_override=None):
    # Refiner parameters and memory policy do not affect the original. Hash active media
    # before clipping, conditioning or TELA startup, including same-name replacements.
    config = mgr.read(home / "dapao-tela.json")
    config.update(plan.get("models",{}))
    model = {}
    for k in ("checkpoint","text-encoder","tokenizer","video-vae","turbo-vae","audio-vae",
              "audio-latent-stats","lora","lora_strength"):
        if not plan["use_lora"] and k.startswith("lora"):
            continue
        if k in config:
            model[k] = config[k]
    files = {}
    def stamp(path):
        if path is None:
            return None
        p = Path(path)
        if p not in files:
            files[p] = ref.file_hash(p)
        return files[p]
    def tensor(t):
        if t is None:
            return None
        x=t.detach().cpu().float().contiguous().numpy()
        return [list(x.shape),hashlib.sha256(memoryview(x).cast("B")).hexdigest()]
    audio = None if guide_override is None else [guide_override["sample_rate"],tensor(guide_override["waveform"])]
    return _hash([1,plan["seed"],plan["steps"],plan["use_lora"],settings,model,
                  stamp(first),stamp(guide),[[kind,stamp(path),stamp(dub)] for kind,path,dub in groups],
                  tensor(first_override[:1]) if first_override is not None else None,audio])


def index_path(home, signature):
    if not isinstance(signature,str) or not KEY.fullmatch(signature):
        raise ValueError("视频记录无效。")
    return home / "rerun_cache" / (signature + ".json")


def lookup(home, signature):
    path=index_path(home,signature)
    if not path.exists():
        return None
    try:
        data=mgr.read(path)
        if data.get("version")!=1 or data["signature"]!=signature or not ref.IDENT.fullmatch(data["id"]):
            raise ValueError()
        if data["kind"] not in ("latent","video","shots") or data["filename"]!=data["id"]+"_base.mp4":
            raise ValueError()
        return data
    except (KeyError,TypeError,ValueError,OSError,AttributeError) as e:
        raise ValueError("原视频记录损坏。请恢复缓存或换种子重新生成。本次没有运行主模型。") from e


def _render_video(home, job, timing):
    """The same upstream TELA renderer as the normal 25 fps graph, called only on a cache miss."""
    import nodes
    from .segments import _probe
    magi2._check_upstream()
    ident=datetime.datetime.now().strftime("%Y%m%d_%H%M%S")+f"_{job['width']}x{job['height']}_s{job['seed']}_{secrets.token_hex(4)}"
    path=ref.output_dir()/(ident+"_base.mp4")
    if path.exists():
        raise FileExistsError(path)
    with magi2._lock:
        state=magi2._ensure(job["vram_mode"],job["auto_release"],task_rows=job["rows"],use_lora=job["use_lora"],model_overrides=job.get("models"))
    server=dict(server_url=state["url"],model="",api_key="")
    try:
        fn=nodes.NODE_CLASS_MAPPINGS["TelaVideoRender"]()
        with timing.watch(managed_log(home,state)):
            output=fn.render(server_url=state["url"],server=server,prompt=job["prompt"],size=f"{job['width']}x{job['height']}",
                             frames=job["frames"],seed=job["seed"],audio="generate",steps=job["steps"],
                             output_path=str(path),advanced=job["advanced"])
        if Path(output[0]).resolve()!=path.resolve():
            raise RuntimeError("TELA 的实际输出与指定路径不一致。")
    finally:
        if job["auto_release"]:
            nodes.NODE_CLASS_MAPPINGS["TelaFreeVRAM"]().free_vram(state["url"],server=server)
    frames=_probe(path,job["width"],job["height"],job["frames"],25)
    return path,dict(id=ident,kind="video",width=job["width"],height=job["height"],frames=frames,
                     fps=25,seed=job["seed"],condition=job["key"],sha256=ref.file_hash(path),vae=job["vae"],
                     prompt_sha256=hashlib.sha256(job["prompt"].encode("utf8")).hexdigest())


def generate(home,job,node_id=None):
    timing=Sampling(job,node_id)
    LOG.info("[dapao-TELA] 准备加载模型 · %d×%d · %g 帧/秒 · %d 步 · 种子 %d",
             job["width"],job["height"],job["source_fps"],job["steps"],job["seed"])
    if job["source_fps"]==25:
        path,record=_render_video(home,job,timing)
    else:
        with mgr.lock(home):
            path,meta,_=ref.draft(job,home,timing=timing)
        record=dict(id=meta["id"],kind="latent",width=meta["width"],height=meta["height"],
                    frames=meta["frames"],fps=12.5,seed=job["seed"])
    if len(timing.seconds)==job["steps"]:
        record["step_seconds"]=timing.seconds
    return path,record


def _finish_video(home,record,method,strength,model,adapter):
    """Reuse the tested video re-encoding pass on a single, continuous 25 fps clip."""
    import folder_paths
    from .movie import chunks
    from .segments import _probe,_tools
    source=ref.output_dir()/record["filename"]
    if not source.is_file() or source.resolve().parent!=ref.output_dir().resolve() or ref.file_hash(source)!=record["sha256"]:
        raise ValueError("原片缺失或已被替换。请还原文件。本次未重新生成。")
    key=record["condition"]
    if not KEY.fullmatch(key) or ref.file_hash(home/"conditions"/(key+".bin"))!=key:
        raise ValueError("精修需要的文本数据缺失。请恢复原缓存。")
    weights=ref._models(False).get(model)
    lora=ref._models(True).get(adapter)
    vae=record.get('vae') or 'Wan2.2_VAE.pth'
    enc=folder_paths.get_full_path("vae","Wan2.2_VAE.pth" if vae=="auto" else vae)
    if not weights or not lora or not enc or not Path(enc).is_file():
        raise FileNotFoundError("请检查精修模型、一步精修 LoRA 和原片的 VAE。已保留原片。")
    iw,ih=record["width"],record["height"]
    n=record["frames"]
    base,native,visible=output_shape(iw,ih,25,method)
    LOG.info("[dapao-TELA] 原片 %d×%d · 精修输入 %d×%d · 输出 %d×%d",iw,ih,*base,*visible)
    pieces=chunks([dict(count=n)],n)
    pieces[0].update(seed=record["seed"],condition=key,prompt_sha256=record["prompt_sha256"])
    free=ref._available(home)
    tokens=(pieces[0]["padded"]//4*2+1)*(native[0]//16)*(native[1]//16)
    if free is not None and free<8500+int(tokens*13000/1048576):
        raise RuntimeError("显存不足以精修这个尺寸。已保留原片。")
    cache=home/"rerun_cache"/record["signature"]
    cache.mkdir(exist_ok=True,parents=True)
    ref._room(cache,4)
    name=f"{record['id']}_R{strength}_{visible[0]}x{visible[1]}_{secrets.token_hex(4)}"
    run=cache/name
    run.mkdir(exist_ok=False)
    args=dict(movie=True,refine=True,model_files=record.get("models",{}),source=str(source),source_hash=record["sha256"],home=str(home),
              base={"shape":base},encoded_with=str(enc),model=str(weights),adapter=str(lora),
              segments=pieces,frames=n,internal=native,visible=visible,strength=strength,cache=str(cache),ffmpeg=_tools(home))
    info=ref._run_worker(home,run,args,dict(os.environ))
    _probe(run/"result.mp4",*visible,n,25,True)
    result=ref._publish(run/"result.mp4",name+".mp4")
    return result,info


def output_shape(width,height,fps,method):
    base=(width,height)
    if fps==25 and method==ref.AUTO and (width,height) in ((1280,720),(720,1280)):
        base=(896,512) if width>height else (512,896)
    internal,visible=ref.dimensions(*base,method)
    return ref.refiner_grid(*base,method,internal),internal,visible


def refine(home,record,method,strength,model,adapter):
    if type(strength) is not int or not 1<=strength<=600:
        raise ValueError("精修强度请选择 1–600。")
    with mgr.lock(home):
        if record["kind"]=="video":
            return _finish_video(home,record,method,strength,model,adapter)
        out,meta,info=ref.finish(home,record["id"],method,strength,model,adapter)
        return out,info


def _stage(node_id,stage,shot=""):
    if node_id is None:
        return
    from server import PromptServer
    instance=PromptServer.instance
    if instance is not None and instance.client_id:
        instance.send_sync("dapao.tela.stage",{"node":str(node_id),"stage":stage,"shot":shot,
                           "prompt_id":getattr(instance,"last_prompt_id",None)},instance.client_id)


class DapaoTelaMagi2Video:
    CATEGORY="dapao-TELA"
    DESCRIPTION="第一次运行生成视频。种子和输入相同再运行，只读取原片做 Refiner 精修。每次精修都保留原片。"
    RETURN_TYPES=("VIDEO",)
    RETURN_NAMES=("视频",)
    FUNCTION="produce"
    OUTPUT_NODE=True

    @classmethod
    def INPUT_TYPES(cls):
        def models(adapter):
            try:
                return list(ref._models(adapter)) or [ref.DEFAULT_ADAPTER if adapter else ref.DEFAULT_MODEL]
            except (ImportError,OSError,AttributeError):
                return [ref.DEFAULT_ADAPTER if adapter else ref.DEFAULT_MODEL]
        return {"hidden":{"node_id":"UNIQUE_ID"},"required":{
            "options":("TELA_OPTS",),
            "strength":("INT",{"display_name":"精修强度","default":220,"min":1,"max":600,
                               "tooltip":"只影响精修。220 为训练值，120 更接近原片。"}),
            "output_size":(["自动","保留画面边缘","宽高各 2 倍"],{"display_name":"精修尺寸","default":"自动"}),
            "refiner_model":(models(False),{"display_name":"精修模型"}),
            "adapter":(models(True),{"display_name":"一步精修 LoRA"}),
        }}

    @classmethod
    def VALIDATE_INPUTS(cls,refiner_model,adapter):
        return True if all(isinstance(x,str) for x in (refiner_model,adapter)) else "请选择精修模型和 LoRA。"

    @classmethod
    def IS_CHANGED(cls,**kwargs):
        return float("nan")

    def produce(self,options,strength,output_size,refiner_model,adapter,node_id=None):
        from comfy_api.latest import InputImpl
        output_size={"自动":ref.AUTO,"保留画面边缘":ref.TRAINED,"宽高各 2 倍":ref.DOUBLE}.get(output_size,output_size)
        job=options.get("dapao_stage",{})
        if job.get("phase")!="quick":
            raise ValueError("请连接 TELA 生成参数、智能素材和视频结果节点。")
        home=magi2._service_dir()
        sig=job["signature"]
        started=time.monotonic()
        record=lookup(home,sig)
        if record is not None:
            _stage(node_id,"refine")
            LOG.info("[dapao-TELA] 同种子同输入，跳过主模型，精修 %s",record["id"])
            out,info=refine(home,record,output_size,strength,refiner_model,adapter)
            stage="refine"
            text=f"精修完成 · 已跳过主模型 · {info['width']}×{info['height']} · 25 帧/秒"
        else:
            if job.get("reuse") or "key" not in job:
                raise RuntimeError("原片缓存发生变化，已停止，不会重新生成。")
            _stage(node_id,"base")
            out,record=generate(home,job)
            record.update(version=1,signature=sig,filename=out.name)
            path=index_path(home,sig)
            path.parent.mkdir(parents=True,exist_ok=True)
            mgr.write(path,record)
            stage="base"
            text=f"原片完成 · {record['width']}×{record['height']} · {record['fps']:g} 帧/秒"
        elapsed=round(time.monotonic()-started,2)
        text+=f" · 种子 {record['seed']} · {elapsed:g} 秒\n{out}"
        LOG.info("[dapao-TELA] %s",text)
        return {"ui":{"stage":[stage],"filename":[out.name],"base":[record["filename"]],"seed":[record["seed"]],
                      "elapsed":[elapsed],"text":[text]},"result":(InputImpl.VideoFromFile(str(out)),)}


class DapaoTelaMagi2Studio:
    """The self-contained canvas uses the same encoder and options as the legacy graph."""
    CATEGORY="dapao-TELA"
    FUNCTION="prepare"
    RETURN_TYPES=("VIDEO","DAPAO_ORIGINAL")
    RETURN_NAMES=("原片","精修数据")
    DESCRIPTION="全能参考只固定开场。多图切镜按每张镜头图分别起拍。开启精修后自动保存两版，固定输入可复用原片。"

    @staticmethod
    def _options():
        import nodes
        return nodes.NODE_CLASS_MAPPINGS["TelaAdvancedOptions"]

    @classmethod
    def INPUT_TYPES(cls):
        from .media import DapaoTelaMagi2Media
        from .choices import menus
        schema=DapaoTelaMagi2Media.INPUT_TYPES()
        required=dict(schema["required"])
        required["width"]=("INT",dict(required["width"][1],default=848))
        required["height"]=("INT",dict(required["height"][1],default=480))
        required["seconds"]=("FLOAT",dict(required["seconds"][1],max=30.0))
        required.update(DapaoTelaMagi2Generate.INPUT_TYPES()["required"])
        required.update(spark_enabled=("BOOLEAN",{"default":True,"display_name":"Spark 加速","tooltip":"优先计算相关画面块，减少每步计算量。关闭时保留比例不生效。"}),
                        spark_topk=("FLOAT",{"default":0.25,"min":0.05,"max":0.95,"step":0.05,"display_name":"Spark 保留比例","tooltip":"建议从 0.25 开始。数值越大，参与比较的画面块越多，帧数和分辨率不变。"}))
        required.update(menus())
        required["lora_strength"]=("FLOAT",{"default":1.0,"min":0.0,"max":2.0,"step":0.05,"display_name":"加速 LoRA 强度"})
        optional={}
        advanced=cls._options().INPUT_TYPES()["optional"]
        for k in ("sampler","shift","knots","spark_warmup","step_cache","ref_tokens","ref_cache",
                  "latent_upscaler","controlnet","extra_options"):
            if k in advanced:
                optional[k]=advanced[k]
        return {"required":required,"optional":optional,"hidden":{"node_id":"UNIQUE_ID"}}

    @classmethod
    def VALIDATE_INPUTS(cls,lora,use_lora):
        # A disabled accelerator must not require the original machine's files.
        return True if not use_lora or isinstance(lora,str) else "请选择本机的加速 LoRA。"

    @classmethod
    def IS_CHANGED(cls,**kwargs):
        return float("nan")

    def prepare(self,mode,track,assets,prompt,width,height,seconds,fps,seed,steps,use_lora,vram_mode,
                auto_release,spark_enabled,spark_topk,checkpoint,text_encoder,vae,audio_decoder,
                turbo_vae,lora,lora_strength,node_id=None,**options):
        from .media import DapaoTelaMagi2Media
        from .choices import resolve
        from comfy_api.latest import InputImpl
        home=magi2._service_dir()
        magi2._prepare_studio(home)
        config=DapaoTelaMagi2Generate().settings(seed,steps,use_lora,vram_mode,auto_release)[0]
        selections=dict(checkpoint=checkpoint,text_encoder=text_encoder,turbo_vae=turbo_vae,lora=lora)
        config["dapao_stage"]["models"]=resolve(selections,use_lora,lora_strength)
        adv=self._options()().build(spark="on" if spark_enabled else "off",
                                    spark_topk=spark_topk if spark_enabled else 0.0,**options)[0]
        started=time.monotonic()
        _stage(node_id,"media")

        def one(mode,track,assets,prompt,seconds,guide=None,shot=""):
            shot_started=time.monotonic()
            data=DapaoTelaMagi2Media().route(mode,track,assets,prompt,width,height,seconds,fps,
                        advanced=adv,server=config,guide_override=guide,text_encoder=text_encoder,vae=vae,audio_decoder=audio_decoder)
            job=data[1]["dapao_stage"]
            sig=job["signature"]
            record=lookup(home,sig)
            reused=record is not None
            if reused:
                out=ref.output_dir()/record["filename"]
                if not out.exists() and record['kind']=='latent':
                    folder,info=ref.take_record(home,record["id"])
                    out=ref._publish(folder/"base.mp4",info["preview"])
                if not out.is_file() or record.get("sha256") and ref.file_hash(out)!=record["sha256"]:
                    raise ValueError("原片缺失或已被替换。请恢复原片或换种子重新生成。")
                LOG.info("[dapao-TELA] 原片可用，已跳过编码和主模型。")
            else:
                if job.get("reuse") or "key" not in job:
                    raise RuntimeError("原片缓存发生变化，已停止，不会重新生成。")
                LOG.info("[dapao-TELA] 素材和提示词准备完成 · %.2f 秒",time.monotonic()-shot_started)
                _stage(node_id,"base",shot)
                out,record=generate(home,job,node_id)
                record.update(version=1,signature=sig,filename=out.name,sha256=ref.file_hash(out),
                              models=job.get("models",{}),audio_decoder=audio_decoder)
                path=index_path(home,sig)
                path.parent.mkdir(parents=True,exist_ok=True)
                mgr.write(path,record)
            return out,record,reused,data[5]

        from .media import _read_assets
        active=_read_assets(assets)
        if active.get("page")=="shots":
            from . import shots
            out,record,reused,note=shots.prepare(home,active,prompt,seconds,fps,track,one,node_id)
        else:
            # Editing a different page must never invalidate the original's cache.
            if "cutDraft" in active:
                del active["cutDraft"]
                assets=json.dumps(active,ensure_ascii=False)
            out,record,reused,note=one(mode,track,assets,prompt,seconds)
        LOG.info("[dapao-TELA] %s · %.2f 秒 · 等待后续节点保存。","已复用原片" if reused else "原片已生成",time.monotonic()-started)
        receipt={"signature":record["signature"],"id":record["id"],"reused":reused}
        return {"ui":{"stage":["reuse" if reused else "base"],"seed":[seed],"filename":[out.name],"text":[note]},
                "result":(InputImpl.VideoFromFile(str(out)),receipt)}


NATIVE="按模型比例（不裁边）"
TWICE="宽高各 2 倍"
OUTPUT_METHODS={NATIVE:ref.TRAINED,ref.FHD:ref.FHD,TWICE:ref.DOUBLE,
                "自动":ref.AUTO,"保留画面边缘":ref.TRAINED}


class DapaoTelaMagi2Refine:
    CATEGORY="dapao-TELA"
    FUNCTION="run"
    RETURN_TYPES=("VIDEO",)
    RETURN_NAMES=("视频",)
    DESCRIPTION="开启即精修。原片已有缓存时跳过主模型；新输入先生成原片，再自动精修。Ctrl+B 可旁路此节点。"

    @classmethod
    def INPUT_TYPES(cls):
        settings=DapaoTelaMagi2Video.INPUT_TYPES()["required"]
        settings["output_size"]=([NATIVE,ref.FHD,TWICE],{"default":NATIVE,"display_name":"精修输出尺寸",
            "tooltip":"按模型比例会保留画面边缘。短边 1080P 可直接使用已有原片，常规竖屏为 1080×1920，横屏为 1920×1080。宽高各 2 倍直接翻倍。"})
        settings["strength"]=("INT",{**settings["strength"][1],
            "tooltip":"控制精修重绘的幅度。默认 220，重画细节较多。120 较保留原片肤质。与输出分辨率无关。"})
        return {"required":{"video":("VIDEO",{"display_name":"原片"}),"source":("DAPAO_ORIGINAL",{"display_name":"精修数据"}),
                            **{k:settings[k] for k in ("strength","output_size","refiner_model","adapter")}},
                "hidden":{"node_id":"UNIQUE_ID"}}

    @classmethod
    def VALIDATE_INPUTS(cls,refiner_model,adapter,output_size=None):
        if output_size is not None and output_size not in OUTPUT_METHODS:
            return "请选择有效的精修输出尺寸。"
        return DapaoTelaMagi2Video.VALIDATE_INPUTS(refiner_model,adapter)

    @classmethod
    def IS_CHANGED(cls,**kwargs):
        return float("nan")

    def run(self,video,source,strength,output_size,refiner_model,adapter,node_id=None):
        # Bypass belongs to the canvas. Reaching this node always means refine.
        from comfy_api.latest import InputImpl
        home=magi2._service_dir()
        record=lookup(home,source["signature"])
        if not record or record["id"]!=source["id"]:
            raise ValueError("原片记录发生变化。请重新确认种子与素材。")
        if output_size not in OUTPUT_METHODS:
            raise ValueError("请选择有效的精修输出尺寸。")
        method=OUTPUT_METHODS[output_size]
        _,_,target=output_shape(record["width"],record["height"],record["fps"],method)
        previous="复用原片，跳过主模型" if source["reused"] else "原片已生成，继续精修"
        _stage(node_id,"refine")
        started=time.monotonic()
        LOG.info("[dapao-TELA] %s · Refiner 输出 %d×%d · 强度 %d",previous,*target,strength)
        if record["kind"]=="shots":
            from . import shots
            out,info=shots.finish(home,record,method,strength,refiner_model,adapter,node_id)
        else:
            out,info=refine(home,record,method,strength,refiner_model,adapter)
        if (info.get("width"),info.get("height"))!=target:
            raise RuntimeError("精修结果尺寸与所选尺寸不符。原片已保留。")
        LOG.info("[dapao-TELA] 精修完成 · %d×%d · %.2f 秒 · 等待保存。",*target,time.monotonic()-started)
        return {"ui":{"stage":["refine"],"filename":[out.name],"seed":[record["seed"]]},
                "result":(InputImpl.VideoFromFile(str(out)),)}
