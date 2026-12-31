"""Independent first-frame shots. No previous-frame carry, blending or frame interpolation."""
import datetime
import json
import logging
import math
import re
import secrets
import tempfile
import time
from pathlib import Path

LOG = logging.getLogger("dapao-TELA")


def schedule(shots, seconds, fps, prompt, ref_count=0):
    """Turn optional absolute cut times into half-open frame ranges, once, before sampling."""
    if fps not in (12.5, 25) or not (1 <= seconds <= 30):
        raise ValueError("多图切镜支持 12.5 或 25 帧/秒，总时长不超过 30 秒。")
    total = math.ceil(fps * seconds - 1e-6)
    if not isinstance(shots, list) or len(shots) < 2:
        raise ValueError("多图切镜需要至少两张镜头图。单图请使用首帧模式。")
    if len(shots) * math.ceil(fps) > total:
        raise ValueError("每个镜头至少 1 秒，请增加总时长或减少镜头。")
    points = {0: 0, len(shots): total}
    for i, shot in enumerate(shots):
        if not isinstance(shot, dict) or not isinstance(shot.get("file"), str) or not shot["file"]:
            raise ValueError(f"请为镜头 {i+1} 选择一张开场图片。")
        at = shot.get("at")
        if at is None or at == "":
            continue
        if type(at) not in (int, float) or not 0 <= at < seconds or (i == 0 and at):
            raise ValueError(f"镜头 {i+1} 的切入时间无效，第一镜从 0 秒开始。")
        points[i] = math.floor(at * fps + .5)
    indices = sorted(points)
    for a,b in zip(indices,indices[1:]):
        for i in range(a+1,b):
            points[i] = points[a] + math.floor((points[b]-points[a])*(i-a)/(b-a)+.5)
    rows = []
    for i, shot in enumerate(shots):
        start, end = points[i], points[i+1]
        count = end-start
        if count < math.ceil(fps):
            raise ValueError(f"镜头 {i+1} 不足 1 秒。切入时间需递增，清空时间可自动均分。")
        local = shot.get("prompt","")
        if not isinstance(local, str):
            raise ValueError(f"镜头 {i+1} 的提示词无效。")
        text = "\n\n".join(x for x in (prompt.strip(),local.strip()) if x)
        if not text:
            raise ValueError(f"请填写全片提示词或镜头 {i+1} 的动作。")
        for tag in re.findall(r"(?<![a-zA-Z0-9_])ref_(\d+)(?![a-zA-Z0-9_])",text,re.I):
            if not 1 <= int(tag) <= ref_count:
                raise ValueError(f"镜头 {i+1} 的 ref_{tag} 缺少对应的共用参考。镜头图不占参考编号。")
        # The 12.5 fps single-shot path rounds to the nearest latent. Request enough,
        # then trim only tail padding. The requested 25 fps frame count already rounds up.
        request = (1 + 4*math.ceil((count-1)/4)) if fps == 12.5 else count
        rows.append(dict(start=start, count=count, file=shot["file"], prompt=text, duration=request/fps))
    return rows


def _audio(data, track, rows, fps):
    """Split a fixed guide at the exact timeline sample boundaries instead of repeating its start."""
    from . import media
    if track == media.TRACKS[0]:
        return [(track,None)]*len(rows)
    if track not in media.TRACKS[1:]:
        raise ValueError("请重新选择声音用途。")
    path = media._local_file(data.get("guide"), "audio", "引导音轨")
    with tempfile.TemporaryDirectory(prefix="dapao-shot-audio-") as tmp:
        original,_ = media._cut(path, data.get("guideClip"),"audio",Path(tmp),"guide",reference=False)
        wave = media._guide_wave(original,None)
    audio = []
    for part in rows:
        offset = round(part["start"]*44100/fps)
        n = round(part["count"]*44100/fps)
        sample = wave[:,offset:offset+n]
        if track == media.TRACKS[1]:
            import torch
            sample = torch.nn.functional.pad(sample,(0,n-sample.shape[-1]))
        elif sample.shape[-1] < 1024:
            audio.append((media.TRACKS[0],None))
            continue
        audio.append((track,dict(waveform=sample.unsqueeze(0),sample_rate=44100)))
    return audio


def _merge(home, sources, w, h, rate, name, audio_fade):
    from . import refinement as ref
    from .segments import _join, _tools
    root = home / "rerun_cache"
    root.mkdir(parents=True, exist_ok=True)
    ref._room(root,1)
    with tempfile.TemporaryDirectory(dir=root, prefix="join-") as tmp:
        folder=Path(tmp)
        target=folder/"joined.mp4"
        # Use frame trims. Skip is always zero, so there can never be an overlap.
        _join(_tools(home),folder,sources,w,h,rate,target,margin=int(audio_fade))
        return ref._publish(target,name)


def part_file(out, raw, take):
    if take > raw:
        raise ValueError("实际输出帧数短于镜头，已保留成功的镜头。")
    return dict(file=str(out.resolve()), count=take, raw_frames=raw, skip=0)


def prepare(home, data, common, seconds, fps, track, one, node_id):
    from . import quick, media, refinement as ref, runtime_manager as mgr
    from comfy.model_management import throw_exception_if_processing_interrupted as check
    items = data.get("items", [])
    if not isinstance(items,list) or not all(isinstance(x,dict) for x in items):
        raise ValueError("共用参考列表无效。")
    rows = schedule(data.get("shots"),seconds,fps,common,sum(x.get("enabled",True) is not False for x in items))
    for i,part in enumerate(rows,1):
        media._check_image(media._local_file(part["file"],"image",f"镜头 {i} 首帧"))
    tracks = _audio(data,track,rows,fps)
    receipts, sources, report, reused = [], [], [], True
    for i,(part,(audio,guide)) in enumerate(zip(rows,tracks),1):
        check()
        label = f"镜头 {i}/{len(rows)}"
        started=time.monotonic()
        quick._stage(node_id,"media",label)
        a = dict(version=1,page="refs",first=part["file"],items=items,guide="")
        if "budget" in data:
            a["budget"]=data["budget"]
        LOG.info("[dapao-TELA] %s · 切入 %.2f 秒 · 保留 %d 帧",label,part["start"]/fps,part["count"])
        out,r,hit,note = one(media.AUTO,audio,json.dumps(a,ensure_ascii=False),part["prompt"],part["duration"],guide,label)
        if r["kind"] not in ("video","latent") or r["fps"]!=fps:
            raise ValueError("镜头缓存类型或帧率不匹配。")
        reused &= hit
        sources.append(part_file(out,r["frames"],part["count"]))
        receipts.append(dict(signature=r["signature"], id=r["id"], count=part["count"], start=part["start"]))
        LOG.info("[dapao-TELA] %s · %s · %.2f 秒",label,"已复用原片" if hit else "原片完成",time.monotonic()-started)
        report.append(f"{label} · {part['start']/fps:.2f} 秒 · {'复用' if hit else '新生成'} · {part['count']} 帧\n{note}")
    sig = quick._hash(["independent-cuts-v1",fps,receipts,track])
    record = quick.lookup(home,sig)
    if record:
        out=ref.output_dir()/record["filename"]
        if out.is_file() and ref.file_hash(out)==record["sha256"]:
            return out,record,reused,"\n".join(report)
    check()
    w,h,seed = r['width'],r['height'],r['seed']
    ident=datetime.datetime.now().strftime("%Y%m%d_%H%M%S")+f"_{w}x{h}_s{seed}_{secrets.token_hex(4)}"
    quick._stage(node_id,"join")
    fade = track != media.TRACKS[1]
    out=_merge(home,sources,w,h,fps,ident+"_base.mp4",fade)
    record=dict(signature=sig,id=ident,kind="shots",version=1,frames=sum(s["count"] for s in sources),
                width=w,height=h,fps=fps,seed=seed,sha256=ref.file_hash(out),filename=out.name,shots=receipts,audio_fade=fade)
    mgr.write(quick.index_path(home,sig), record)
    return out,record,reused,"\n".join(report)


def finish(home, record, method, strength, model, adapter, node_id):
    """Never mix latents or motion from two different camera angles."""
    from . import quick, refinement as ref
    from comfy.model_management import throw_exception_if_processing_interrupted as check
    parts=record["shots"]
    scale=2 if record['fps']==12.5 else 1
    originals=[]
    if len(parts)<2 or sum(p['count'] for p in parts)!=record["frames"]:
        raise ValueError("切镜记录损坏，请恢复本机缓存。")
    for p in parts:
        r=quick.lookup(home,p['signature'])
        if not r or r["id"]!=p["id"] or r['kind'] not in ('latent','video') or r["fps"]!=record["fps"]:
            raise ValueError("缺少镜头对应的原片记录，未启动主模型。")
        originals.append(r)
    sources=[]
    for i,(p,r) in enumerate(zip(parts,originals),1):
        check()
        label=f"镜头 {i}/{len(parts)}"
        started=time.monotonic()
        quick._stage(node_id,"refine",label)
        LOG.info("[dapao-TELA] %s · 独立精修",label)
        out,info=quick.refine(home,r,method,strength,model,adapter)
        LOG.info("[dapao-TELA] %s · 精修完成 · %.2f 秒",label,time.monotonic()-started)
        sources.append(part_file(out,info["frames"],p["count"]*scale))
    w,h=info['width'],info['height']
    check()
    quick._stage(node_id,"join")
    name=f"{record['id']}_R{strength}_{w}x{h}_{secrets.token_hex(4)}.mp4"
    out=_merge(home,sources,w,h,25,name,record["audio_fade"])
    return out,dict(width=w,height=h,fps=25,frames=record["frames"]*scale)
