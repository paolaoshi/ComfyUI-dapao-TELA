"""Local, whitelisted, per-run MAGI-2 model selections."""
from pathlib import Path
import os
from . import magi2, runtime_manager as mgr

DEFAULTS={
 "checkpoint":"w4a8_sharded/model.safetensors.index.json",
 "text_encoder":"qwen3.5_27b_w4a8_int.safetensors",
 "vae":"Wan2.2_VAE.pth","audio_decoder":"ear_vae",
 "turbo_vae":"turbo_vae/model.safetensors",
 "lora":"magi2_dmd2_v3_4-6step_WIP_g0042.safetensors",
}
ROLES={"checkpoint":"checkpoint","text_encoder":"text-encoder","turbo_vae":"turbo-vae","lora":"lora"}


def local():
    import folder_paths
    home=magi2._service_dir()
    cfg=mgr.read(home/"dapao-tela.json") if (home/"dapao-tela.json").is_file() else {}
    found={k:{} for k in ROLES}
    for name,field in ROLES.items():
        if not cfg.get(field):
            continue
        p=(home/os.path.expandvars(cfg[field])).resolve()
        if p.is_file():
            key=p.parent.name+"/"+p.name if p.name in ("model.safetensors.index.json","model.safetensors") else p.name
            found[name][key]=p
    for name,category in (("checkpoint","diffusion_models"),("checkpoint","checkpoints"),
                          ("text_encoder","text_encoders"),("turbo_vae","vae"),("lora","loras")):
        try:
            roots=folder_paths.get_folder_paths(category)
        except KeyError:
            continue
        for folder in roots:
            base=Path(folder)
            for prefix in ("","magi2","MAGI-2-ComfyUI"):
                d=base/prefix
                if not d.is_dir():continue
                patterns={
                 "checkpoint":("w4a8_sharded/model.safetensors.index.json","magi2*w4a8*/*.safetensors.index.json","magi2*w4a8_int*.safetensors"),
                 "text_encoder":("qwen3.5*27b*w4a8*int*.safetensors",),
                 "lora":("magi2*dmd*.safetensors","magi2*distill*step*.safetensors"),
                 "turbo_vae":("turbo_vae/model.safetensors","MAGI-2-TurboVAED/model.safetensors")
                }[name]
                for pattern in patterns:
                    for f in sorted(d.glob(pattern)):
                        if not f.is_file() or 'refiner' in f.name.lower():continue
                        key=f.relative_to(base).as_posix()
                        found[name].setdefault(key,f.resolve())
    return found


def author_lists():
    import nodes
    result={}
    for cls,k in (("MAGI2W4A8TextEncode","text_encoder"),("MAGI2W4A8EncodeReferences","vae"),("MAGI2W4A8EncodeReferences","audio_decoder")):
        node=nodes.NODE_CLASS_MAPPINGS.get(cls)
        if node:
            vals=node.INPUT_TYPES()["required"][k][0]
            if isinstance(vals,(list,tuple)):result[k]=list(vals)
    return result


def menus():
    a=local();official=author_lists()
    out={}
    for k,preferred in DEFAULTS.items():
        values=list(a.get(k,{}))
        if k in ("vae","audio_decoder"):values=official.get(k,[])
        if k=="text_encoder" and k in official:
            values=[v for v in official[k] if v.replace("\\","/") in a[k]]
        if not values:values=[preferred]
        values=sorted(set(values),key=lambda x:(x!=preferred,x))
        out[k]=(values,{"default":values[0]})
    return out


def resolve(selections,use_lora,strength):
    if not 0.0<=strength<=2.0:raise ValueError("加速 LoRA 强度请选择 0 到 2。")
    home=magi2._service_dir()
    cfg=mgr.read(home/"dapao-tela.json")
    options=local()
    overrides={}
    for name,field in ROLES.items():
        if name=="lora" and not use_lora:continue
        selected=selections[name].replace("\\","/")
        path=options[name].get(selected)
        if path is None or not path.is_file():
            raise FileNotFoundError(f"本机没有可用的 {selected}，请刷新节点后重新选择模型。")
        default=(home/os.path.expandvars(cfg[field])).resolve() if cfg.get(field) else None
        if default!=path:
            from .model_setup import _validate,_FILES
            _validate(path,_FILES[field][2])
            overrides[field]=str(path)
    if use_lora and float(cfg.get("lora_strength",1))!=float(strength):
        overrides["lora_strength"]=float(strength)
    return overrides
