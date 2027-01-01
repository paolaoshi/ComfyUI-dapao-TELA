"""Windows RTX 30 / 40 / 50 series one-time setup for the bundled R2 engine. No workflow submission."""
from pathlib import Path
import os, sys, json, hashlib, subprocess, tempfile, shutil, argparse
bundle=Path(__file__).resolve().parent
node=bundle.parent
comfy=node.parents[1]
root=comfy.parent
private=root/'MAGI2_runtime'
host=Path(sys.executable).resolve().parent
sys.path.insert(0,str(node))
versions=['comfy-kitchen==0.2.44','transformers==5.17.0','tokenizers==0.23.1','huggingface-hub==1.9.0','triton-windows==3.9.0.post30']
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def digest(f):
    with f.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def verify_files(check_models=False):
    missing=[]
    for item in json.loads((bundle/'models.json').read_bytes()):
        path=comfy/'models'/item['path']
        if path.name.startswith('magi2_dmd2_v4_') and not path.exists():continue
        if not path.is_file() or path.stat().st_size!=item['size'] or (check_models and digest(path)!=item['sha256']):missing.append(str(path))
    need(not missing,'请补齐或重新核对以下模型文件\n'+'\n'.join(missing))
def make_launcher(dest,src,packages,comfy_dir):
    dest.mkdir()
    for file in ['python.exe','python313.dll','python3.dll','vcruntime140.dll','vcruntime140_1.dll']:
        shutil.copyfile(src/file,dest/file)
    headers=src if (src/'libs/python313.lib').is_file() and (src/'Include/Python.h').is_file() and 'PY_MINOR_VERSION        13' in (src/'Include/patchlevel.h').read_text('utf8') else bundle/'build_headers'
    for sub in ('include','libs'):
        shutil.copytree(headers/sub,dest/sub)
    lines=[src/'python313.zip',src/'DLLs',src/'Lib',src,packages,src/'Lib/site-packages',comfy_dir]
    (dest/'python313._pth').write_text('\n'.join(map(str,lines))+'\nimport site\n','utf-8')
def check_overlay(exe):
    test="import importlib.metadata as md,sys;assert all(md.version(x.split('==')[0])==x.split('==')[1] for x in "+repr(versions)+");import torch,transformers,comfy_kitchen,tokenizers,triton,diffusers;assert torch.cuda.is_available(), 'PyTorch cannot access CUDA';print('MAGI-2 dependencies OK')"
    subprocess.run([str(exe),'-I','-X','utf8=0','-c',test],check=True,cwd=str(comfy))
def prepare_py(offline):
    if private.exists():
        need((private/'py313/python.exe').is_file(),'已有 MAGI2_runtime 目录不完整，已保留。请先核查目录。')
        check_overlay(private/'py313/python.exe')
        return
    need(not offline,'缺少独立 Python 库，首次准备请联网。')
    need((bundle/'build_headers/libs/python313.lib').is_file(),'缺少 Triton 构建头文件。')
    with tempfile.TemporaryDirectory(dir=root,prefix='magi2-stage-') as tmp:
        staging=Path(tmp)/'env'
        staging.mkdir()
        subprocess.run([sys.executable,'-s','-m','pip','install','--disable-pip-version-check','--no-deps','--only-binary=:all:','--target',str(staging/'packages'),*versions],check=True)
        make_launcher(staging/'py313',host,staging/'packages',comfy)
        check_overlay(staging/'py313/python.exe')
        p=staging/'py313/python313._pth'
        p.write_text(p.read_text('utf8').replace(str(staging/'packages'),str(private/'packages')),'utf8')
        staging.rename(private)
    check_overlay(private/'py313/python.exe')
def deploy(source,target):
    if target.exists():
        need(target.resolve().is_relative_to(target.parent.resolve()) and not target.is_symlink(),'不处理链接目录 '+str(target))
        for f in source.rglob('*'):
            if f.is_file() and '__pycache__' not in f.parts:
                dst=target/f.relative_to(source)
                need(dst.is_file() and digest(f)==digest(dst),'该目录已有不同版本，已保留 '+str(target))
        return
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staging=Path(tmp)/'bundle'
        shutil.copytree(source,staging,ignore=shutil.ignore_patterns('__pycache__'))
        staging.rename(target)
def validate_host():
    import install
    device=install.detect_device()
    install.require_build(device,('86','89','120'))
    print('[dapao-TELA]',install.describe(device),flush=True)
    return device

def check_bundle():
    import runtime_manager as mgr
    engine=bundle/'r2-rtx'
    need(bool(mgr._RTX_FILES) and mgr.fingerprint(engine/'bin')==mgr._RTX_FILES,
         '三架构引擎不完整或与节点版本不匹配。请重新合并整个节点目录。')
    for rel,h in json.loads((bundle/'runtime.sha256.json').read_bytes()).items():
        f=bundle/rel
        need(f.is_file() and digest(f)==h,'运行库文件缺失或已更改 '+str(f))
    return engine

def prepare_locked(home, offline, port, roots=None, automatic=False, verify=False):
    """Called with the launcher lock held, before any CUDA work or service start."""
    import install,runtime_manager as mgr,runtime_deps,model_setup
    device=validate_host()
    index=home/'active_runtime.json'
    previous=mgr.read(index) if index.is_file() else {}
    active=previous.get('active',{})
    if active:
        need(active.get('sha256') and mgr.fingerprint(mgr.bin_dir(home,active['name']))==active['sha256'],
             '已安装的引擎与本机记录不符，请先核对安装目录。已保留现有文件。')
    elif (home/'dapao-tela.json').exists() or index.exists() or (home/'runtime/bin/tela.exe').exists():
        raise RuntimeError('检测到未登记的手动配置，已保留。请先核对 active_runtime.json。')
    # Preserve working SM120 builds. Recognized legacy engines on SM8.x
    # move to an independently versioned runtime without touching old files.
    same=mgr.is_r2(active) and (active['sha256']==mgr._RTX_FILES or device[1]=='12.0')
    if active and not same:
        legacy=json.loads((node/'runtime_release.json').read_bytes())['files']
        known={k[4:]:v for k,v in legacy.items() if k.startswith('bin/')}
        need(mgr.is_r2(active) or active['sha256']==known,
             '检测到其他引擎版本，未自动替换，请保留原配置并核对版本。')
    if (automatic and same and (home/'dapao-tela.json').is_file()
        and (private/'py313/python.exe').is_file() and (home/'refiner_backend/refiner.py').is_file()
        and (home/'refiner_backend/refiner_quant.py').is_file()):
        return '复用已校验的 R2 运行库。'
    need(home==root/'MAGI2_Tela_Lab','自定义 TELA 目录请先独立配置，未覆盖。')
    need(sys.version_info[:2]==(3,13) and (host/'python313.zip').is_file() and (comfy/'main.py').is_file()
         and (comfy/'custom_nodes/MAGI-2-ComfyUI/win_isolated.py').is_file(),
         '首次安装需要 Windows x64 便携版 Python 3.13 和配套 MAGI-2-ComfyUI。请先合并两个节点目录。')
    need(not mgr.listening(mgr.PORT),'请先在空闲时关闭旧版 TELA 服务，再准备环境。')
    if not automatic:verify_files(verify)
    install.ensure_rtx_files(home,offline)
    engine=check_bundle()
    prepare_py(offline)
    deps=runtime_deps.prepare_dependencies(home,offline)
    install.verify(engine,deps,dict(version='0.6.3',abi=5))
    install.check_cuda_image(engine,deps)
    if not same:
        name='r2-rtx-'+mgr._RTX_FILES['tela.exe'][:12] if active or (home/'runtime').exists() else 'runtime'
        target=home/'runtime' if name=='runtime' else home/'versions'/name
        need(target.resolve().is_relative_to(home.resolve()),'引擎版本路径超出运行目录。')
        deploy(engine,target)
        need(mgr.fingerprint(mgr.bin_dir(home,name))==mgr._RTX_FILES,'部署后的引擎校验失败，未切换。')
    deploy(bundle/'refiner_backend',home/'refiner_backend')
    if not (home/'auto_deps.json').exists() or not install.dependencies_installed(home):
        mgr.write(home/'auto_deps.json',deps)
    if not same:
        if index.exists():
            with tempfile.NamedTemporaryFile(mode='wb',dir=home,prefix='active_runtime.before-rtx-',suffix='.json',delete=False) as bk:
                bk.write(index.read_bytes())
        mgr.write(index,dict(active=dict(name=name,version='0.6.3',abi=5,reference_format=2,
                  sha256=mgr._RTX_FILES),previous=active or previous.get('previous')))
    if not automatic or (home/'dapao-tela.json').is_file():
        model_setup.prepare_models(home,roots or [comfy/'models'],deps['cuda_bin'],port)
        mgr.paths(home)
    return 'R2 已准备，模型按需由工作流检查。'

def main():
    import install,runtime_manager as mgr
    ap=argparse.ArgumentParser()
    ap.add_argument('--check-only',action='store_true')
    ap.add_argument('--verify-models',action='store_true')
    ap.add_argument('--offline',action='store_true')
    ap.add_argument('--port',type=int,default=8898)
    args=ap.parse_args()
    if args.check_only:
        validate_host()
        check_bundle()
        verify_files(args.verify_models)
        print('显卡架构、运行库和模型文件检查完成。未安装环境或开始推理。');return
    home=install.default_home()
    home.mkdir(exist_ok=True)
    with mgr.lock(home):
        print(prepare_locked(home,args.offline,args.port,verify=args.verify_models))
    print('准备完成。重启 ComfyUI 后打开 TELA 工作流。')
if __name__=='__main__':main()
