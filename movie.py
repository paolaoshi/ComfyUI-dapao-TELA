"""Postprocess a previously completed TELA series. Never imports or invokes a video sampler."""
from __future__ import annotations
import json,os,re,secrets,time,hashlib
from pathlib import Path

# A cut points at its own concrete export; never follow a mutable "latest" pointer.
CUT=re.compile(r"([0-9]{8}_[0-9]{6}_[0-9a-f]{8})_\d{3,4}x\d{3,4}_cut(?:[0-9]|1[012])_[0-9a-f]{8}")

def group_for(selected):
    match=CUT.fullmatch(selected) if isinstance(selected,str) else None
    return match[1] if match else selected

def catalog():
    from . import seams
    ids=[]
    for ident in seams.albums():
        p=seams.folder()/ident
        ids.append(ident)
        ids.extend(sorted((f.stem for f in p.glob('*.json') if CUT.fullmatch(f.stem)
                          and group_for(f.stem)==ident and (p.parent/(f.stem+'.mp4')).is_file()),reverse=True))
    return ids

def movie_input(selected):
    from . import seams
    from .refinement import file_hash
    ident=group_for(selected)
    path,meta,plan=seams.read_album(ident)
    original=meta
    if ident!=selected:
        rec=path/(selected+'.json')
        if not rec.is_file() or rec.resolve().parent!=path:raise ValueError("找不到所选接缝版本的记录。不会重新生成。")
        original=json.loads(rec.read_bytes())
        if original.get('source')!=ident or original.get('filename')!=selected+'.mp4':
            raise ValueError("接缝版本与本组片段不匹配。")
    name=original.get('filename','')
    if not (name.startswith(ident+'_') and re.fullmatch('[0-9A-Za-z_]+[.]mp4',name)):raise ValueError('成片文件名异常。')
    file=path.parent/name
    if not file.is_file() or file.resolve().parent!=path.parent or file_hash(file)!=original.get('sha256'):
        raise ValueError("720P 成片缺失或被替换。请恢复原视频，或用已有分段只修接缝。不会重跑主模型。")
    clips=original.get('clips') or meta['done']
    if len(clips)!=len(meta['done']) or sum(c['count']for c in clips)!=meta['frames']:
        raise ValueError("成片的切点与分段记录不一致。")
    return path,file,meta,plan,clips,original['sha256']

def chunks(rows,total,context=8):
    # Keep neighbouring frames around every boundary. Global even frame positions are sampled once at 12.5 fps.
    # Decode one segment with context and keep only the non-overlapping interval.
    pieces=[];cur=0
    for i,row in enumerate(rows):
        n=row['count']
        if type(n) is not int or n<=0:raise ValueError('分段帧数不合法。')
        end=cur+n
        # A camera cut starts its own sequence. Never borrow visual context from a different shot.
        first=cur if row.get('shot_cut') else max(0,cur-context)//2*2
        stop=end if i+1<len(rows) and rows[i+1].get('shot_cut') else min(total,end+context)
        half=(stop-first+1)//2
        # Decoder returns 8*k + 1 actual images; pad from the last available image without extending the delivery.
        align=1+4*max(1,(half+2)//4,(end-first-1+7)//8)
        k=align//4
        if 8*k+1<end-first or not (half<=align<=half+4):raise ValueError("时间轴对齐失败。")
        pieces.append(dict(index=i,first=first,stop=stop,raw=half,padded=align,trim=cur-first,count=n,offset=cur))
        cur=end
    if total!=cur:raise ValueError("源片帧数与采样记录不一致。")
    return pieces

def finish(home,selected,strength,model,adapter):
    from . import refinement as ref, runtime_manager as mgr
    from .segments import _probe,_tools
    import folder_paths
    if type(strength) is not int or not 1<=strength<=600:raise ValueError("精修强度范围 1 到 600。")
    start=time.monotonic()
    with mgr.lock(home):
        path,src,record,plan,cuts,sha=movie_input(selected)
        iw,ih=plan['width'],plan['height'];frames=record['frames']
        if record['fps']!=25 or (iw,ih) not in ((1280,720),(720,1280)):
            raise ValueError("成片二阶只接原生 720P、25 fps 的横版或竖版续拍成片。其他规格保留原片。")
        _probe(src,iw,ih,frames,25,True)
        files=ref._models(False);weight=files.get(model);lora=ref._models(True).get(adapter)
        if not weight or not lora:raise FileNotFoundError("请在 #24 选已安装的 Refiner 模型和一步 LoRA。720P 成片保留。")
        name=plan.get('vae','Wan2.2_VAE.pth')
        if name in ('auto',''):name='Wan2.2_VAE.pth'
        enc=folder_paths.get_full_path('vae',name)
        if not enc or not Path(enc).is_file():raise FileNotFoundError(f"缺少原片编码器 {name}，未启动生成。")
        base=(896,512) if iw>ih else (512,896)
        native,visible=ref.dimensions(*base,ref.AUTO)
        pieces=chunks(cuts,frames)
        for p,r,prompt in zip(pieces,record['done'],plan['prompts'],strict=True):
            key=r['condition']
            if not re.fullmatch('[a-f0-9]{64}',key):raise ValueError("文字条件编号异常。")
            f=home/'conditions'/(key+'.bin')
            if not f.is_file() or f.resolve().parent!=(home/'conditions').resolve() or ref.file_hash(f)!=key:
                raise ValueError(f"第 {p['index']+1} 段文字条件缺失或损坏。请恢复 {key}.bin，不会重跑 720P。")
            p.update(seed=r['seed'],condition=key,prompt_sha256=hashlib.sha256(prompt.encode('utf8')).hexdigest())
        free=ref._available(home)
        tok=max((p['padded']//4*2+1)*(native[0]//16)*(native[1]//16) for p in pieces)
        if free is not None and free<8500+int(tok*13000/1048576):raise RuntimeError("可用显存不足。保留 720P 成片，请稍后再点二阶。")
        cache=home/'segment_cache'/'refiner'/sha
        cache.mkdir(parents=True,exist_ok=True);ref._room(cache,4);ref._room(path,2)
        name=f"{record['id']}_R{strength}_{visible[0]}x{visible[1]}_{secrets.token_hex(4)}"
        run=cache/name;run.mkdir(exist_ok=False)
        args=dict(movie=True,refine=True,source=str(src),source_hash=sha,home=str(home),base={'shape':base},
                  encoded_with=str(enc),model=str(weight),adapter=str(lora),segments=pieces,frames=frames,internal=native,
                  visible=visible,strength=strength,cache=str(cache),ffmpeg=_tools(home))
        info=ref._run_worker(home,run,args,dict(os.environ))
        file=run/'result.mp4'
        _probe(file,*visible,frames,25,True)
        if ref.file_hash(src)!=sha:raise RuntimeError('源成片变更，二阶结果已保留在缓存。')
        target=path.parent/(name+'.mp4')
        if target.exists():raise FileExistsError(target)
        import shutil
        shutil.move(file,target)
        elapsed=round(time.monotonic()-start,2)
        mgr.write(path/(name+'.json'),dict(info,original=src.name,source_id=selected,source_sha256=sha,
                   filename=target.name,sha256=ref.file_hash(target),elapsed=elapsed))
        message=f"成片二阶 · 复用 {len(cuts)} 段 · {visible[0]}×{visible[1]} · 25 fps · {frames/25:g} 秒 · {elapsed:g} 秒完成 · 保留原声\n{target}"
        return {'ui':{'stage':['movie'],'subdir':[record['id']],'episode':[selected],'source':[src.name],
                  'parts':[r['file']for r in record['done']],'filename':[target.name],'text':[message],'elapsed':[elapsed]},
                  'result':(str(target),)}
