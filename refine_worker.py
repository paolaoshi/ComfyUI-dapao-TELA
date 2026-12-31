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
selected=task.get("model_files",base.get("model_files",{}) if isinstance(base,dict) else {})
turbo_dir=Path(selected["turbo-vae"]).parent if selected.get("turbo-vae") else models/"vae/turbo_vae"
audio_name=base.get("audio_decoder","ear_vae") if isinstance(base,dict) else "ear_vae"
audio_dir=models/"vae"/(audio_name if audio_name not in ("auto","") else "ear_vae")
if audio_dir.resolve().parent!=(models/"vae").resolve() and not audio_dir.resolve().is_relative_to((models/"vae").resolve()):
    raise ValueError("音频 VAE 路径无效。")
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
        # At 12.5 fps keep the original samples intact. Only the spatial grid
        # of the temporary video latent changes; temporal indices and audio do not.
        bw,bh=task.get("refine_grid",(w,h))
        if (bw,bh)!=(w,h):
            if min(bw,bh)<16 or max(bw,bh)>4096 or bw%16 or bh%16:
                raise ValueError("精修输入尺寸无效。原片已保留。")
            samples["video_lat"]=torch.nn.functional.interpolate(
                vid.float(),size=(bh//16,bw//16),mode="bilinear",align_corners=False)
            samples.update(width=bw,height=bh)
        info["refine_grid"]=[bw,bh]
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
    images,audio,fps=pipeline.decode_samples(samples,turbo_dir,audio_dir,tile_size=tile,
                            audio_stats_override=str(models/"diffusion_models/audio_latent_stats.safetensors"))
    info.update(decode_s=round(time.monotonic()-t1,3),tile=tile,decode_peak_gib=round(torch.cuda.max_memory_allocated()/2**30,3))
    expected=n*(2 if task["refine"] else 1)
    if tuple(images.shape)!=(expected,h,w,3) or fps!=expected*12.5/n:raise RuntimeError("解码输出与底片不匹配。")
    encode(images,audio,fps,visible)
    info.update(width=visible[0],height=visible[1],fps=fps,frames=expected,seconds=n/12.5,total_s=round(time.monotonic()-t0,3))
    (run/"result.json").write_text(json.dumps(info,ensure_ascii=False,indent=2),"utf8")



def read_condition(item):
    f=home/"conditions"/(item['condition']+".bin")
    with f.open("rb") as stream:
        magic,size,count,a,i,v,_,_,_,_,_,_=struct.unpack("<12I",stream.read(48))
        if magic!=0x52325632 or not 0<count<=65536 or size>1048576 or a>20 or i>50 or v>10:
            raise RuntimeError("无效的 MAGI-2 图文条件。")
        stream.seek(8*(a+i)+12*v,1)
        if hashlib.sha256(stream.read(size)).hexdigest()!=item['prompt_sha256']:raise RuntimeError("文字条件与分段不一致。")
        return torch.frombuffer(bytearray(stream.read(count*5120*2)),dtype=torch.bfloat16).reshape(count,5120)

def _sane(t,shape):
    if tuple(t.shape)!=shape or not torch.isfinite(t).all():raise RuntimeError(f"无效的二阶缓存，期望 {shape}。")
    return t

def _save_cache(t,f):
    from safetensors.torch import save_file
    tmp=f.with_suffix('.tmp')
    save_file({'video':t.detach().float().cpu().contiguous()},str(tmp))
    tmp.replace(f)

def _hash_obj(*parts):
    return hashlib.sha256(json.dumps(parts,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def _identity(path):
    stat=Path(path).stat()
    return [str(path),stat.st_size,stat.st_mtime_ns]

@torch.inference_mode()
def movie_pass():
    import numpy as np,functools
    torch.set_num_threads(5)
    started=time.monotonic()
    pipeline.ensure_magi2_imports(paths.find_magi2_code_dir())
    from magi_local.backend.native.vae2_2 import get_vae2_2
    from magi_local.backend.native.sampling import _vae_input
    from magi_local.backend.native.turbo_vaed import get_turbo_vaed
    from magi_local.backend.native.config import load_config
    ec=load_config(str(pipeline.NATIVE_CONFIG)).evaluation_config
    dev=torch.device('cuda')
    bw,bh=base['shape'];w,h=task['internal'];ow,oh=task['visible']
    ff=task['ffmpeg'];pieces=task['segments'];cache=Path(task['cache'])
    result=dict(width=ow,height=oh,fps=25,frames=task['frames'],seconds=task['frames']/25,base=[bw,bh],
                native=[w,h],strength=task['strength'],source_sha256=task['source_hash'],segments=[])
    # Each pass releases its weights before the next. Never keep frames for the entire film on the card.
    enc=None
    torch.cuda.reset_peak_memory_stats()
    for j,item in enumerate(pieces):
        t=time.monotonic()
        key=_hash_obj('encoded-v1',task['source_hash'],item['first'],item['stop'],item['padded'],bw,bh,_identity(task['encoded_with']))
        refined=_hash_obj('refined-v1',key,item['seed'],item['condition'],task['strength'],w,h,
                          _identity(task['model']),_identity(task['adapter']))
        f=cache/('wan_'+key+'.safetensors')
        shape=(48,(item['padded']-1)//4+1,bh//16,bw//16)
        stat=dict(**item,encoded=key,refined=refined,cache_hit=f.is_file(),refine_hit=(cache/('ref_'+refined+'.safetensors')).is_file())
        if not f.is_file():
            if enc is None:enc=get_vae2_2(task['encoded_with'],dev,weight_dtype=torch.float32)
            vf=f"trim=start_frame={item['first']}:end_frame={item['stop']},select=not(mod(n\\,2)),scale={bw}:{bh}:flags=lanczos,setsar=1"
            arr=subprocess.run([ff,'-nostdin','-v','error','-threads','3','-i',str(source),'-an','-vf',vf,
                '-fps_mode','passthrough','-f','rawvideo','-pix_fmt','rgb24','pipe:1'],stdout=subprocess.PIPE,
                check=True,timeout=240,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)).stdout
            images=np.frombuffer(arr,dtype=np.uint8).reshape(-1,bh,bw,3).copy()
            if len(images)!=item['raw']:raise RuntimeError(f"第 {j+1} 段取帧数异常。")
            if item['padded']>len(images):images=np.pad(images,((0,item['padded']-len(images)),(0,0),(0,0),(0,0)),mode='edge')
            lat=enc.encode(_vae_input(images,dev))[0].detach().cpu()
            _save_cache(_sane(lat,shape),f)
            del lat,arr,images
        else:_sane(load_file(str(f))['video'],shape)
        stat['encode_s']=round(time.monotonic()-t,3);result['segments'].append(stat)
        print('WAN',j+1,len(pieces),stat['encode_s'],'cached',stat['cache_hit'],flush=True)
    del enc
    result['encode_peak_gib']=round(torch.cuda.max_memory_allocated()/2**30,3)
    gc.collect();torch.cuda.empty_cache();torch.cuda.reset_peak_memory_stats()
    stage=load_stage()
    stage.predict=functools.partial(stage.predict,budget=1<<17)
    weights=None
    result['load_s']=0
    for j,stat in enumerate(result['segments']):
        t=time.monotonic()
        out=cache/('ref_'+stat['refined']+'.safetensors')
        shape=(48,1+stat['padded']//4*2,h//16,w//16)
        if not out.is_file():
            if weights is None:
                weights=stage.load(task['model'],task['adapter'],'cuda')
                torch.cuda.synchronize();result['load_s']=round(time.monotonic()-t,3)
            t=time.monotonic()
            sample={'video_lat':load_file(str(cache/('wan_'+stat['encoded']+'.safetensors')))['video'],
                    'batch_size':1,'fps':12.5,'width':bw,'height':bh}
            def tick(i):
                print(f"segment {j+1}/{len(pieces)}, block {i+1}/30, layer {int((j*30+i+1)/len(pieces))}/30",
                      round(time.monotonic()-t,2),flush=True)
            new=stage.refine(sample,[read_condition(stat)],weights,w,h,stat['seed'],'cuda',tick,task['strength'])
            _save_cache(_sane(new['video_lat'],shape),out)
            del sample,new
        stat['refine_s']=round(time.monotonic()-t,3)
    del weights
    result['refine_peak_gib']=round(torch.cuda.max_memory_allocated()/2**30,3)
    gc.collect();torch.cuda.empty_cache();torch.cuda.reset_peak_memory_stats()
    turbo=get_turbo_vaed(str(turbo_dir),dev,torch.bfloat16)
    vf=f'crop={ow}:{oh}:{(w-ow)//2}:{(h-oh)//2},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p'
    args=[ff,'-nostdin','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r','25','-i','pipe:0',
          '-i',str(source),'-map','0:v:0','-map','1:a:0','-vf',vf,'-c:v','libx264','-preset','fast','-crf','13',
          '-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-c:a','copy','-movflags','+faststart',str(run/'result.mp4')]
    sent=0
    with subprocess.Popen(args,stdin=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
        for j,stat in enumerate(result['segments']):
            t=time.monotonic()
            f=cache/('ref_'+stat['refined']+'.safetensors')
            lat=_sane(load_file(str(f))['video'],(48,1+stat['padded']//4*2,h//16,w//16))
            frames=pipeline._decode_video_tiled(turbo,lat[None],dev,spatial_stride=ec.vae_stride[1],tile_size=384)
            frames=frames[:,stat['trim']:stat['trim']+stat['count']]
            if frames.shape[1]!=stat['count']:raise RuntimeError('解码帧不足。')
            stat['decode_s']=round(time.monotonic()-t,3)
            for frame in frames.permute(1,2,3,0):
                proc.stdin.write(frame.detach().float().mul(.5).add(.5).mul(255).round_().clamp_(0,255).to('cpu',torch.uint8).contiguous().numpy().tobytes())
                sent+=1
            del frames,lat
            torch.cuda.empty_cache()
            stat['decode_mux_s']=round(time.monotonic()-t,3)
            print(f"DECODED {j+1}/{len(pieces)} frames={sent}",flush=True)
        proc.stdin.close()
        if proc.wait(timeout=120)!=0:raise RuntimeError('FFmpeg 封装失败。')
    if sent!=task['frames']:raise RuntimeError("输出帧数变化。")
    def adts_hash(p):
        raw=subprocess.check_output([ff,'-v','error','-i',str(p),'-map','0:a:0','-c:a','copy','-f','adts','pipe:1'],
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        return hashlib.sha256(raw).hexdigest()
    result['audio_sha256']=adts_hash(source)
    if result['audio_sha256']!=adts_hash(run/'result.mp4'):raise RuntimeError('原声音轨不一致。')
    result['decode_peak_gib']=round(torch.cuda.max_memory_allocated()/2**30,3)
    result['total_s']=round(time.monotonic()-started,3)
    (run/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf8')


if __name__=="__main__":
    import math
    if task.get("movie"):movie_pass()
    else:main()
