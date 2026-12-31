"""Native TELA shots. Persist each successful pass before conditioning the next one."""
from __future__ import annotations
import datetime,hashlib,json,logging,math,os,re,secrets,shutil,subprocess,time
from pathlib import Path

MODE="分段续拍 · 原生直出"
SUBDIR="MAGI-2/Segments"
LOG=logging.getLogger("dapao-TELA")
MARK=re.compile(r"(?m)^[ \t]*(?:\d{1,3}[｜|.][ \t]*)?(\d+(?:\.\d+)?)\s*(?:秒|s)?\s*(?:–|—|-|~|至|－)\s*(\d+(?:\.\d+)?)\s*(?:秒|s)(?=[ \t｜|：:\r\n]|$)[ \t]*",re.I)
PART=re.compile(r"(?m)^[ \t]*【第\s*(\d+)\s*段】[ \t]*")

def frame_plan(seconds,rate,span,margin=0):
    if not (1<=seconds<=60 and rate in (12.5,25) and type(span) is int and 2<=span<=10):
        raise ValueError("分段续拍总长 1–60 秒，单段 2–10 秒，帧率只支持 12.5 或 25。")
    def snap(x):return math.floor(x*rate+.5)
    end=snap(seconds)
    plan=[]
    for start in range(0,math.ceil(seconds),span):
        lo=snap(start);hi=min(end,snap(start+span))
        if hi<=lo:continue
        trim=int(lo>0)
        # Decode an extra frame for the anchor and ignore the decoder's 25 fps duplicate tail.
        want=max(1,math.ceil((hi-lo+trim-1)/4))+1
        native=4*(want-1)+1+int(rate==25)
        plan.append(dict(start=lo,count=hi-lo,skip=trim,native=native))
    if margin:
        from .seams import handles
        overlap=[0,*handles(plan,margin),0]
        for i,p in enumerate(plan):
            p.update(pre=overlap[i],post=overlap[i+1])
            p['skip']+=overlap[i]
            count=p['count']+p['skip']+p['post']
            p['native']=4*max(1,math.ceil((count-1)/4))+1+int(rate==25)
    return plan

def shot_plan(prompt,seconds,rate,span,margin,enabled,has_reference):
    """Keep one shot in a single pass where safe. Never use a stale close-up as the next shot's anchor."""
    base=frame_plan(seconds,rate,span,margin)
    if not enabled or not has_reference or len(base)<2 or PART.search(prompt):
        return base
    if re.search(r"一镜到底|一镜直落|不切镜|不换镜|不得切镜|禁止切镜|连续长镜头|single[ -]take|no cuts?",prompt,re.I):
        return base
    marks=list(MARK.finditer(prompt))
    if len(marks)<2:return base
    def snap(t):return math.floor(t*rate+.5)
    times=[(float(x[1]),float(x[2]))for x in marks]
    if snap(times[0][0]) or snap(times[-1][1])!=snap(seconds):return base
    if any(snap(v)<=snap(u)for u,v in times) or any(snap(v)!=snap(a)for (_,v),(a,_) in zip(times,times[1:])):
        return base
    # Only numbered storyboard shots or explicit camera changes may reset the visual condition.
    edges=set()
    for i,m in enumerate(marks[1:],1):
        body=prompt[m.end():marks[i+1].start() if i+1<len(marks) else None].lstrip()[:65]
        if re.match(r"^\s*\d{1,3}[｜|]",m[0]) or re.search(r"切到|切换到|切入|硬切|镜头切换|转场|cut to",body,re.I):
            edges.add(snap(times[i][0]))
    if not edges:return base
    max_shift=round(min(1.25,span*.24)*rate)
    total=snap(seconds);options={0:(0,[])}
    for j,par in enumerate(base):
        nominal=par['start']+par['count']
        choices={nominal} if nominal==total else {nominal}|{e for e in edges if abs(e-nominal)<=max_shift}
        nxt={}
        for n in sorted(choices):
            for last,(score,history) in options.items():
                length=n-last
                if not 0<length<=min(snap(10),snap(span)+max_shift):continue
                if length<min(par['count'],snap(max(1,span*.55))):continue
                val=score+abs(n-nominal)+.25*abs(length-par['count'])
                if n!=total and n not in edges:val+=max_shift*3
                if n not in nxt or nxt[n][0]>val:nxt[n]=(val,history+[n])
        options=nxt
    if total not in options:return base
    boundaries=[0,*options[total][1]]
    if not any(n in edges for n in boundaries[1:-1]):return base
    parts=[dict(start=u,count=v-u,shot_cut=(u in edges)) for u,v in zip(boundaries,boundaries[1:])]
    from .seams import handles
    padding=[0,*[0 if p['shot_cut'] else n for p,n in zip(parts[1:],handles(parts,margin))],0]
    for j,p in enumerate(parts):
        anchor=bool(j and not p['shot_cut'])
        p.update(pre=padding[j],post=padding[j+1],skip=padding[j]+int(anchor))
        need=p['count']+p['skip']+p['post']
        p['native']=4*max(1,math.ceil((need-1)/4))+1+int(rate==25)
    return parts



def scripts(prompt,parts,rate):
    if not prompt.strip():raise ValueError("请填写提示词。")
    explicit=list(PART.finditer(prompt))
    if explicit:
        if [int(m[1]) for m in explicit]!=list(range(1,len(parts)+1)):
            raise ValueError(f"分段正文应按顺序提供 {len(parts)} 段，每段独占一行写【第1段】等标题。")
        common=prompt[:explicit[0].start()].strip()
        result=[]
        for i,m in enumerate(explicit):
            value=prompt[m.end():explicit[i+1].start() if i+1<len(explicit) else None].strip()
            if not value:raise ValueError(f"第 {i+1} 段正文为空。")
            result.append((common+"\n\n"+value).strip())
        return result
    matches=list(MARK.finditer(prompt))
    if not matches:return [prompt]*len(parts)
    section=re.search(r"(?m)^【[^】\n]+】",prompt[matches[-1].end():])
    stop=matches[-1].end()+section.start() if section else len(prompt)
    before=prompt[:matches[0].start()].strip()
    after=prompt[stop:].strip()
    shots=[]
    for i,m in enumerate(matches):
        u,v=float(m[1]),float(m[2])
        if v<=u or (shots and shots[-1][0]>u):raise ValueError("请按时间顺序写分镜起止秒数。")
        body=prompt[m.end():matches[i+1].start() if i+1<len(matches) else stop].strip()
        shots.append((u,v,body))
    total=sum(p['count'] for p in parts)/rate
    result=[]
    for index,p in enumerate(parts):
        a=(p['start']-p.get('pre',0))/rate;b=(p['start']+p['count']+p.get('post',0))/rate
        block=[]
        for u,v,body in shots:
            if "shot_cut" in p:
                if abs(u-a)<=.500001/rate:u=a
                if abs(v-b)<=.500001/rate:v=b
                if abs(v-a)<=.500001/rate or abs(u-b)<=.500001/rate:continue
            if u>=b or v<=a:continue
            carry="承接首帧，不重复起手。" if u<a else ""
            block.append(f"{len(block)+1:02d}｜{max(u-a,0):.2f}–{min(v,b)-a:.2f}秒\n{carry}{body}")
        if not block:raise ValueError(f"时间轴缺少第 {index+1} 段内容。请补齐或用【第1段】分段填写。")
        prefix=re.sub(r"(?<![\d.])"+re.escape(f"{total:g}")+r"秒(?=[、，,的])",f"{b-a:g}秒",before)
        mid="只表演下列时间范围内的动作。" if not index else "延续首帧人物的姿态、站位、运镜和动作方向，只表演下列时间范围内的动作。"
        if p.get("shot_cut"):
            mid="此处按分镜直接切入新的机位。按原参考图维持人物五官、肤色、服饰和场景光线，只表演以下镜头，不重放上一镜。"
        result.append("\n\n".join(filter(None,[prefix,mid,*block,after])))
    return result

def _tools(home):
    path=home/'auto_deps.json'
    d=json.loads(path.read_bytes()) if path.exists() else {}
    ff=d.get('ffmpeg_exe') or shutil.which('ffmpeg')
    if not ff or not Path(ff).is_file():
        import imageio_ffmpeg
        ff=imageio_ffmpeg.get_ffmpeg_exe()
    return str(ff)

def _run(argv):
    return subprocess.run(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        timeout=240,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),check=True).stdout

def _frame(ff,f,pos,w,h):
    import numpy as np
    import torch
    raw=_run([ff,'-v','error','-i',str(f),'-vf',f'select=eq(n\\,{pos})','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','pipe:1'])
    if len(raw)!=w*h*3:raise RuntimeError('无法提取上一段的末帧，已保留成功片段。')
    return torch.from_numpy(np.frombuffer(raw,dtype=np.uint8).copy().reshape(1,h,w,3)).float()/255.

def _probe(f,w,h,n,rate,exact=False):
    import av
    with f.open('rb') as buf,av.open(buf) as m:
        if not len(m.streams.audio) or not len(m.streams.video):raise RuntimeError("缺少视频或音轨。")
        a=m.streams.audio[0];v=m.streams.video[0]
        frames=v.frames or sum(1 for _ in m.decode(video=0))
        if (v.width,v.height)!=(w,h) or abs(float(v.average_rate)-rate)>.001 or frames<n or (exact and frames!=n):
            raise RuntimeError(f"视频核验失败：{v.width}×{v.height}，{frames} 帧。")
        if a.duration and float(a.duration*a.time_base)<n/rate-.09:raise RuntimeError("分段声音时长不足。")
        return frames

def _fingerprint(spec,first,guide,info):
    from .refinement import file_hash
    digest=hashlib.sha256(json.dumps(info,sort_keys=True,ensure_ascii=False).encode())
    for group in (spec or {}).get('groups',[]):
        for k in sorted(group):
            digest.update((k+file_hash(Path(group[k]))).encode())
    for t in (first,guide):
        if t is not None:digest.update(t.detach().cpu().float().contiguous().numpy().tobytes())
    return digest.hexdigest()

def _rows(home,key,w,h,n,rate):
    from .capacity import actual_rows
    rows=actual_rows(home/'conditions'/(key+'.bin'),w,h,n/rate,rate)
    if rows>262143:raise ValueError("单段和参考素材仍超出 TELA 限制，请缩短每段或减少参考素材。")
    return rows

def _join(ff,folder,records,w,h,rate,target,margin=0,logfile=None):
    from .refinement import command_child
    args=[ff,'-nostdin','-v','error','-y','-filter_complex_threads','3']
    video=[];filters=[];total=0
    # Each audio crossfade straddles the selected frame boundary. Extend both clips
    # by half the fade first, so overlaps do not change the global clock.
    gaps=[]
    for a,b in zip(records,records[1:]):
        room=min(a['raw_frames']-a['skip']-a['count'],b['skip'])
        gaps.append(441 if room>0 and margin else 0)
    trims=[0,*gaps,0]
    for i,p in enumerate(records):
        args+=['-threads','2','-i',str(folder/p['file'])]
        n=p['count'];s=p['skip']
        video.append(f'[v{i}]')
        filters.append(f'[{i}:v]trim=start_frame={s}:end_frame={s+n},setpts=PTS-STARTPTS,setsar=1[v{i}]')
        start=round(s*44100/rate)-trims[i];length=round(n*44100/rate)+trims[i]+trims[i+1]
        flt=f'[{i}:a]aresample=44100,atrim=start_sample={start}:end_sample={start+length},asetpts=PTS-STARTPTS,apad=whole_len={length},atrim=end_sample={length}'
        if margin and i and not trims[i]:flt+=',afade=t=in:st=0:d=0.006'
        if margin and i+1<len(records) and not trims[i+1]:flt+=f',afade=t=out:st={length/44100-.006:.6f}:d=0.006'
        filters.append(flt+f'[a{i}]')
        total+=n
    filters.append(''.join(video)+f'concat=n={len(records)}:v=1:a=0,settb=AVTB,setpts=N/({rate:g}*TB)[v]')
    prev='a0'
    for j,fade in enumerate(gaps,1):
        op=f'acrossfade=ns={2*fade}:c1=tri:c2=tri' if fade else 'concat=n=2:v=0:a=1'
        filters.append(f'[{prev}][a{j}]{op}[mix{j}]');prev=f'mix{j}'
    args+=['-filter_complex',';'.join(filters),'-map','[v]','-map',f'[{prev}]','-fps_mode','passthrough',
           '-c:v','libx264','-preset','fast','-crf','14','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k',
           '-movflags','+faststart',str(target)]
    command_child(args,folder,os.environ.copy(),logfile or folder/'join.log',1)
    _probe(target,w,h,total,rate,True)

def generate(home,plan,prompt,spec,image,sound,track,width,height,seconds,fps,text_encoder,vae,audio_decoder,opts):
    from . import runtime_manager as mgr
    from . import refinement as ref
    from .conditioning import prepare_condition
    from .media import _guide,TRACKS
    import folder_paths
    import comfy.model_management as mm
    if opts.get('extra_options'):raise ValueError("分段续拍请清空高级节点的额外参数。")
    has_reference=any(g.get('image_path') for g in (spec or {}).get('groups',[]))
    parts=shot_plan(prompt,seconds,fps,plan['segment_seconds'],plan.get('seam_frames',0),
                    plan.get("prefer_shots",False),has_reference)
    if len(parts)>1:
        LOG.info("[dapao-TELA] 续拍切点 %s",[(p["start"]/fps,"按分镜" if p.get("shot_cut") else "首帧续拍") for p in parts[1:]])
    prompts=scripts(prompt,parts,fps)
    if any(len(p)>16000 for p in prompts):raise ValueError("单段提示词超过 16000 字符。")
    cfg=dict(plan,**ref.base_options(opts),width=width,height=height,fps=fps,track=track,text_encoder=text_encoder,
             vae=vae,audio_decoder=audio_decoder,parts=parts,prompts=prompts)
    running=time.monotonic()
    ff=_tools(home)
    with mgr.lock(home):
        active=mgr.read(home/'active_runtime.json')['active']
        exe=mgr.bin_dir(home,active['name'])
        if active.get('reference_format')!=2 or active.get('abi')!=5 or mgr.fingerprint(exe)!=mgr._R2_FILES:
            raise RuntimeError("分段续拍需要经过核验的本机 R2 运行库。")
        wave=sound['waveform'] if sound else None
        cfg['engine']=active['sha256'];cfg['config']=ref.file_hash(home/'dapao-tela.json')
        key=_fingerprint(spec,image,wave,cfg)
        root=home/'segment_cache'
        folder=root/key
        folder.mkdir(parents=True,exist_ok=True)
        ref._room(folder,3)
        manifest=folder/'progress.json'
        current=mgr.read(manifest) if manifest.is_file() else None
        if current and (current.get('key')!=key or current.get('version')!=1):raise RuntimeError("分段缓存校验失败。")
        if current and current.get('complete'):
            # A new Run after success makes a fresh set. Existing segments and final movies remain untouched.
            current=None
        if current is None:
            ident=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+secrets.token_hex(4)
            current=dict(version=1,key=key,id=ident,done=[],complete=False)
            mgr.write(manifest,current)
        if not re.fullmatch(r'\d{8}_\d{6}_[a-f0-9]{8}',current['id']):raise RuntimeError("分段编号不合法。")
        outdir=Path(folder_paths.get_output_directory())/SUBDIR
        run=outdir/current['id'];run.mkdir(parents=True,exist_ok=True)
        ref._room(run,2)
        mgr.write(run/'plan.json',cfg)
        done=current['done']
        for index,item in enumerate(done):
            if item['file']!=f'part_{index+1:02d}.mp4' or ref.file_hash(run/item['file'])!=item['sha256']:
                raise RuntimeError("分段文件缺失或已被改动。请还原片段或更换种子重新运行。")
        resumed=len(done)
        for i in range(len(done),len(parts)):
            mm.throw_exception_if_processing_interrupted()
            p=parts[i];t0=time.monotonic()
            n=p['native'];seed=(plan['seed']+i)%2**32
            LOG.info('[dapao-TELA] 分段 %s/%s · %sx%s · 种子 %s',i+1,len(parts),width,height,seed)
            first=image if i==0 else None
            if i and not p.get("shot_cut"):
                last=done[-1]
                first=_frame(ff,run/last['file'],last['count']+last['skip']-1-p.get('pre',0),width,height)
            guide=None
            if wave is not None:
                at=round((p['start']-p['skip'])*44100/fps)
                piece=wave[...,at:]
                if piece.numel():
                    guide,_=_guide(None,{'waveform':piece,'sample_rate':44100},track,n/fps,fps)
                elif track==TRACKS[1]:
                    guide,_=_guide(None,{'waveform':wave.new_zeros(1,2,1024),'sample_rate':44100},track,n/fps,fps)
            ref._available(home)
            prompt_i=prompts[i]
            key_i=prepare_condition(home,prompt_i,spec,first_frame=first,guide_audio=guide,width=width,height=height,
                         seconds=n/fps,fps=fps,text_encoder=text_encoder,vae=vae,audio_decoder=audio_decoder,cache_text=True)
            rows=_rows(home,key_i,width,height,n,fps)
            free=ref._available(home)
            args,env=mgr.paths(home,without_lora=not cfg['use_lora'])
            budget=args[args.index('--vram-budget')+1]
            if cfg['vram_mode']=='自动' and budget.lower()=='2gb':budget=mgr.task_budget(free,rows) or budget
            elif cfg['vram_mode']=='低显存':budget='1gb'
            elif cfg['vram_mode']=='高显存':budget=mgr.high_budget(free)
            for k,v in (('--steps',str(cfg['steps'])),('--fps',str(fps)),('--vram-budget',budget),
                        ('--spark',cfg['spark']),('--spark-topk',str(cfg['ratio']))):args[args.index(k)+1]=v
            if cfg['shift']:args.extend(['--shift',cfg['shift']])
            if spec or first is not None or guide is not None:args.extend(['--reference-id',key_i])
            file=f'part_{i+1:02d}.mp4';tmp=run/(file+'.work.mp4')
            cmd=[str(exe/'tela.exe'),'render','--offline','--models',str(home/'models'),*args,'--size',f'{width}x{height}',
                 '--frames',str(n),'--seed',str(seed),'--prompt',prompt_i,'-o',str(tmp)]
            t1=time.monotonic()
            ref.command_child(cmd,home,env,run/f'part_{i+1:02d}.log',cfg['steps'])
            actual=_probe(tmp,width,height,p['count']+p['skip']+p.get('post',0),fps)
            tmp.replace(run/file)
            record=dict(p,file=file,sha256=ref.file_hash(run/file),raw_frames=actual,seed=seed,
                        weight_budget=budget,rows=rows,condition=key_i,anchor=first is not None,
                        prepare_s=round(t1-t0,3),render_s=round(time.monotonic()-t1,3))
            done.append(record)
            mgr.write(manifest,current);mgr.write(run/'record.json',current)
            LOG.info('[dapao-TELA] 完成第 %s 段，已写断点，进程已释放。',i+1)
        name=f"{current['id']}_{width}x{height}_{len(parts)}parts_s{cfg['seed']}.mp4"
        target=outdir/name
        if target.exists():raise FileExistsError(target)
        partial=run/'joined.work.mp4'
        from .seams import select
        margin=plan.get('seam_frames',0)
        clips,info=select(run,done,fps,margin)
        _join(ff,run,clips,width,height,fps,partial,margin)
        current.update(cuts=info,clips=clips,handles=margin)
        partial.replace(target)
        total=sum(p['count'] for p in parts)
        duration=round(time.monotonic()-running,3)
        current.update(complete=True,filename=name,frames=total,fps=fps,elapsed=duration,resumed=resumed,sha256=ref.file_hash(target))
        mgr.write(run/'record.json',current);mgr.write(manifest,current)
        cuts="、".join(f"{p['start']/fps:g}秒" for p in parts if p.get('shot_cut'))
        label=('镜头切换 '+cuts+' · ') if cuts else ''
        peak=max(q['rows'] for q in done)
        msg=f'{label}单段最高 {peak} / 262143 行 · 分段续拍 {len(parts)} 段 · {len(info)} 处接缝 · {width}×{height} · {total} 帧 · {fps:g} fps · {total/fps:g} 秒 · {duration:g} 秒完成 · 复用 {resumed} 段\n{target}'
        return {'phase':'segments','result':str(target),'name':name,'msg':msg,'duration':duration,
                'parts':[p['file'] for p in done],'subdir':current['id']}

def receipt(job):
    return {"ui":{"stage":["segments"],"filename":[job["name"]],"text":[job["msg"]],
                  "parts":job["parts"],"subdir":[job["subdir"]],"episode":[job.get("episode",job["subdir"])],"elapsed":[job["duration"]]},"result":(job["result"],)}
