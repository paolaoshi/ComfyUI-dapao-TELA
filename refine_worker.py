"""One-shot Windows decoder and Refiner; no server registration or implicit model downloads."""
import sys, os, json, struct, gc, time, shutil, hashlib, subprocess, types, importlib.util
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8",errors="replace")
sys.stderr.reconfigure(encoding="utf-8",errors="replace")
run=Path(sys.argv[1])
task=json.loads((run/"task.json").read_bytes())
home=Path(task["home"])
source=Path(task["source"])
base=task["base"]
ui=home.parent/"ComfyUI"
models=ui/"models"
root=home.parent/"MAGI2_runtime"
cuda=root/"packages/triton/backends/nvidia"
os.environ.update(CUDA_HOME=str(cuda),CUDA_PATH=str(cuda),TRITON_DEFAULT_FP_FUSION="1",TRITON_CACHE_DIR=str(root/"jit"))
pkg=types.ModuleType("magi_local")
pkg.__path__=[str(ui/"custom_nodes/MAGI-2-ComfyUI")]
sys.modules[pkg.__name__]=pkg
from magi_local.backend import pipeline,paths
import magi_local.backend as backend
import torch
from safetensors.torch import load_file


def load_stage():
    # The tested backend is installed separately alongside the local R2 engine.
    trusted={"refiner_quant":"8e5bbfff7a1a98c92f72a77c7bfac6fca5aba4b964f0f4f43cf0967fd1f5aa8c",
             "refiner":"7c2d50d6b86531e85ce7788b4ba01661b8496b227465f1b4be3f8cbeb69844a5"}
    for name,digest in trusted.items():
        f=home/"refiner_backend"/(name+".py")
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest()!=digest:
            raise RuntimeError("本机精修后端缺失或版本变化，请重新核验适配。已保留底片。")
        spec=importlib.util.spec_from_file_location("magi_local.backend."+name,f)
        module=importlib.util.module_from_spec(spec)
        sys.modules[spec.name]=module
        spec.loader.exec_module(module)
        setattr(backend,name,module)
    return backend.refiner


def context():
    with (source/"condition.bin").open("rb") as f:
        magic,size,count,a,i,v,fh,fw,g,samples,z0,z1=struct.unpack("<12I",f.read(48))
        if not (magic==0x52325632 and 0<count<=65536 and size<=1048576 and a<=20 and i<=50 and v<=10
                and g<=1335 and samples==g*1024 and z0==z1==0):
            raise RuntimeError("底片文字条件的版本或尺寸不兼容。")
        f.seek(8*(a+i)+12*v,1)
        if hashlib.sha256(f.read(size)).hexdigest()!=base["prompt_sha256"]:
            raise RuntimeError("提示词与该底片不一致。")
        text=torch.frombuffer(bytearray(f.read(count*5120*2)),dtype=torch.bfloat16).reshape(count,5120)
        guide=None
        if samples:
            f.seek(-samples*8,2)
            wave=torch.frombuffer(bytearray(f.read(samples*8)),dtype=torch.float32).reshape(2,samples)
            guide={"waveform":wave,"sample_rate":44100}
    return text,guide


def encode(images,audio,fps,visible):
    import numpy as np
    height,width=images.shape[1:3]
    w,h=visible
    ff=os.environ.get("TELA_FFMPEG") or shutil.which("ffmpeg")
    if not ff:raise RuntimeError("未找到 FFmpeg。")
    argv=[ff,"-nostdin","-v","error","-y","-f","rawvideo","-pix_fmt","rgb24","-s",f"{width}x{height}",
          "-r","25" if fps==25 else "25/2","-i","pipe:0"]
    if task["refine"]:
        argv+=["-i",str(source/"base.mp4")]
        ac=["-c:a","copy"]
    else:
        wav=audio["waveform"][0].T.float().contiguous().numpy()
        if audio["sample_rate"]!=44100 or wav.shape!=(round(len(images)*44100/fps),2) or not np.isfinite(wav).all():
            raise RuntimeError("解码音频与底片时长不匹配。")
        raw=run/"audio.f32le"
        wav.astype("<f4").tofile(raw)
        argv+=["-f","f32le","-ar","44100","-ac","2","-i",str(raw)]
        ac=["-c:a","aac","-b:a","192k"]
    if (width-w,height-h) not in [(0,0),(0,8),(8,0)]:raise RuntimeError("输出尺寸校验失败。")
    vf=f"crop={w}:{h}:{(width-w)//2}:{(height-h)//2},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
    argv+=["-map","0:v:0","-map","1:a:0","-vf",vf,"-c:v","libx264","-preset","fast","-crf","13",
           "-color_primaries","bt709","-color_trc","bt709","-colorspace","bt709","-movflags","+faststart",
           *ac,str(run/"result.mp4")]
    with subprocess.Popen(argv,stdin=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW) as p:
        for frame in images:
            p.stdin.write(frame.float().mul(255).round().clamp(0,255).byte().contiguous().numpy().tobytes())
        p.stdin.close()
        if p.wait(timeout=120):raise RuntimeError("FFmpeg 编码失败。")
    if not task["refine"]:raw.unlink()


@torch.inference_mode()
def main():
    torch.set_num_threads(6)
    t0=time.monotonic()
    text,guide=context()
    data=load_file(str(source/"source.safetensors"),device="cpu")
    w,h,n=base["width"],base["height"],base["frames"]
    vid=data["video"];aud=data["audio"].reshape(-1,64)
    if (tuple(vid.shape)!=(48,(n-1)//4+1,h//16,w//16) or len(aud)!=math.ceil(n/12.5*44100/1024)
            or not torch.isfinite(vid).all() or not torch.isfinite(aud).all()):
        raise RuntimeError("视频或音频采样的尺寸或数值错误。")
    samples={"video_lat":vid,"audio_lat":aud,"batch_size":1,"fps":12.5,"width":w,"height":h,
             "model_path":models/"diffusion_models/w4a8_sharded","code_dir":paths.find_magi2_code_dir(),
             "recommended_tile_size":512,"guide_audio":guide}
    info={"base_id":base["id"],"refine":task["refine"]}
    visible=(w,h)
    torch.cuda.reset_peak_memory_stats()
    if task["refine"]:
        stage=load_stage()
        w,h=task["internal"];visible=task["visible"]
        tokens=w//16*(h//16)*((n-1)//2+1)
        free=torch.cuda.mem_get_info()[0]
        if free<7*2**30+tokens*13000:raise RuntimeError("当前可用显存不足，底片已保留。")
        budget=1<<17 if tokens>450000 else 1<<18
        # Preserve the author's layer scheduling; use its supported smaller accumulator on long clips.
        import functools
        dtype=torch.bfloat16 if tokens*21000+9*2**30>free else None
        stage.predict=functools.partial(stage.predict,budget=budget,dtype=dtype)
        t1=time.monotonic()
        weights=stage.load(task["model"],task["adapter"],"cuda")
        torch.cuda.synchronize()
        info.update(load_s=round(time.monotonic()-t1,3),native=[w,h],strength=task["strength"],tokens=tokens,
                    accumulator=str(dtype or "auto"),attention_budget=budget)
        t1=time.monotonic()
        def tick(i):print("layer",i+1,"/ 30",round(time.monotonic()-t1,2),flush=True)
        samples=stage.refine(samples,[text],weights,w,h,base["seed"],"cuda",tick,task["strength"])
        torch.cuda.synchronize()
        info.update(refine_s=round(time.monotonic()-t1,3),peak_alloc_gib=round(torch.cuda.max_memory_allocated()/2**30,3))
        if not torch.isfinite(samples["video_lat"]).all():raise RuntimeError("精修产生了无效数值。")
        del weights
        gc.collect();torch.cuda.empty_cache()
    t1=time.monotonic()
    tile=384 if w*h*n>240000000 else 512
    images,audio,fps=pipeline.decode_samples(samples,models/"vae/turbo_vae",models/"vae/ear_vae",tile_size=tile,
                            audio_stats_override=str(models/"diffusion_models/audio_latent_stats.safetensors"))
    info.update(decode_s=round(time.monotonic()-t1,3),tile=tile,decode_peak_gib=round(torch.cuda.max_memory_allocated()/2**30,3))
    expected=n*(2 if task["refine"] else 1)
    if tuple(images.shape)!=(expected,h,w,3) or fps!=expected*12.5/n:raise RuntimeError("解码输出与底片不匹配。")
    encode(images,audio,fps,visible)
    info.update(width=visible[0],height=visible[1],fps=fps,frames=expected,seconds=n/12.5,total_s=round(time.monotonic()-t0,3))
    (run/"result.json").write_text(json.dumps(info,ensure_ascii=False,indent=2),"utf8")


if __name__=="__main__":
    import math
    main()
