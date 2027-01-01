"""Offline GPU routing tests. No physical GPU, downloads or real installer."""
from pathlib import Path
import sys,os,unittest,tempfile,types,contextlib,json
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import install,runtime_manager as mgr
from studio_bundle import prepare_studio as setup
from contextlib import ExitStack

class RtxTests(unittest.TestCase):
    def gpu(self,card,mask='0'):
        with patch.object(install.sys,"platform","win32"),patch.object(install.platform,'machine',return_value='AMD64'),\
             patch.dict(os.environ,{'CUDA_VISIBLE_DEVICES':mask}),patch.object(install.subprocess,'check_output',return_value=card):
            return install.detect_device()

    def test_geforce_architectures(self):
        for cc,sm,labels in [('8.6','86',['3050','3060 Ti','3070','3080 Ti','3090']),
                             ('8.9','89',['4060','4070 Ti','4080','4080 SUPER','4090']),
                             ('12.0','120',['5060 Ti','5070','5080','5090 D'])]:
            for name in labels:
                with self.subTest(card=name):
                    dev=self.gpu('0, '+cc+', 616.92, NVIDIA GeForce RTX '+name+', GPU-test')
                    self.assertEqual(install.ARCHES[dev[1]],sm)
                    install.require_build(dev,['86','89','120'])
                    if cc!='12.0':
                        with self.assertRaisesRegex(RuntimeError,'不含该架构'):
                            install.require_build(dev,'120')

    def test_selected_gpu(self):
        raw='0, 8.6, 610.92, Device A, GPU-42a\n1, 8.9, 610.92, Device B, GPU-42b'
        for sel in ['1,0','GPU-42b']:
            self.assertEqual(self.gpu(raw,sel)[3],'Device B')
        for sel in ['2','-1','','GPU-42']:
            with self.assertRaises(RuntimeError):self.gpu(raw,sel)

    def test_unsupported(self):
        for cap,driver in [('7.5','616'),('8.0','616'),('12.1','616'),('8.9','579.99'),('8.9','unknown')]:
            with self.assertRaises(RuntimeError):self.gpu(f'0, {cap}, {driver}, RTX 5090, GPU-any')

    def test_trust(self):
        files={k:'a'*64 for k in mgr._R2_FILES}
        with patch.object(mgr,'_RTX_FILES',files):
            for digests in [files,mgr._R2_FILES]:
                rec=dict(sha256=digests,abi=5,reference_format=2)
                self.assertTrue(mgr.is_r2(rec))
                self.assertFalse(mgr.is_r2(dict(rec,abi=4)))
                self.assertFalse(mgr.is_r2(dict(rec,reference_format=1)))
                with patch.object(mgr,'fingerprint',return_value={}):
                    self.assertFalse(mgr.is_r2(rec,ROOT))
                self.assertFalse(mgr.is_r2(dict(rec,sha256={**digests,'tela.dll':'x'})))

    def test_upgrade_or_reuse(self):
        import runtime_deps,model_setup
        for cc in ('8.6','8.9','12.0'):
            for old in (False,True):
                with self.subTest(cc=cc,old=old),ExitStack() as s:
                    root=Path(s.enter_context(tempfile.TemporaryDirectory())).resolve()
                    home=root/'MAGI2_Tela_Lab';home.mkdir()
                    engine=root/'source';(engine/'bin').mkdir(parents=True)
                    for k in mgr._R2_FILES:(engine/'bin'/k).write_bytes((k+'new').encode())
                    new=mgr.fingerprint(engine/'bin')
                    (home/'dapao-tela.json').write_text('{}') if old else None
                    if old:
                        path=home/'runtime/bin';path.mkdir(parents=True)
                        for k in new:(path/k).write_bytes((k+'old').encode())
                        previous=mgr.fingerprint(path)
                        s.enter_context(patch.object(mgr,'_R2_FILES',previous))
                        mgr.write(home/'active_runtime.json',dict(active=dict(name='runtime',sha256=previous,abi=5,reference_format=2)))
                    for m,k,v in [(mgr,'_RTX_FILES',new),(setup,'root',root),(setup,'host',root),(setup,'private',root/'private'),(setup,'comfy',root)]:
                        s.enter_context(patch.object(m,k,v))
                    for rel in ['python313.zip','main.py','custom_nodes/MAGI-2-ComfyUI/win_isolated.py','private/py313/python.exe','MAGI2_Tela_Lab/refiner_backend/refiner.py','MAGI2_Tela_Lab/refiner_backend/refiner_quant.py']:
                        f=root/rel;f.parent.mkdir(parents=True,exist_ok=True);f.touch()
                    for m,k,v in [(setup,'validate_host',('0',cc)),(install,'ensure_rtx_files',None),(setup,'check_bundle',engine),(setup,'prepare_py',None),(install,'verify',None),(install,'check_cuda_image',None),
                            (runtime_deps,'prepare_dependencies',dict(cuda_bin='CUDA')),(mgr,'paths',None),(mgr,'listening',False),(model_setup,'prepare_models',None)]:
                        s.enter_context(patch.object(m,k,return_value=v))
                    actual_deploy=setup.deploy
                    s.enter_context(patch.object(setup,'deploy',side_effect=lambda src,dst:actual_deploy(src,dst) if src==engine else None))
                    s.enter_context(patch.object(setup.sys,'version_info',(3,13)))
                    setup.prepare_locked(home,True,8898,automatic=True)
                    active=mgr.read(home/'active_runtime.json')['active']
                    self.assertTrue(mgr.is_r2(active,mgr.bin_dir(home,active['name'])))
                    self.assertEqual(active['sha256'],previous if old and cc=='12.0' else new)
                    if old:
                        self.assertEqual(mgr.fingerprint(path),previous)
                        if cc!='12.0':
                            self.assertEqual(mgr.read(home/'active_runtime.json')['previous']['sha256'],previous)
                    if not old:(home/'dapao-tela.json').write_text('{}')
                    with patch.object(setup,'prepare_py',side_effect=AssertionError("unneeded setup")):
                        setup.prepare_locked(home,True,8898,automatic=True)
                    (mgr.bin_dir(home,active['name'])/'tela.exe').write_bytes(b'broken')
                    with self.assertRaisesRegex(RuntimeError,'记录不符'):
                        setup.prepare_locked(home,True,8898,automatic=True)


    def test_native_cuda_doctor(self):
        for cc in (86,89,120):
            gpu=dict(cc=cc,name='simulated',ok=True,kernel_image_ok=True)
            doc=dict(gpu=gpu,build=dict(cuda_architectures='86;89;120'),ok=False)
            def run():
                with patch.object(install.subprocess,'run',return_value=types.SimpleNamespace(stdout=json.dumps(doc),stderr='',returncode=1)):
                    return install.check_cuda_image(ROOT,{'cuda_bin':'runtime'})
            self.assertEqual(run()['cc'],cc)
            gpu['kernel_image_ok']=False
            with self.assertRaisesRegex(RuntimeError,'未能匹配'):run()
            doc['build']['cuda_architectures']='120'
            with self.assertRaisesRegex(RuntimeError,'未包含'):run()

    def test_release_install(self):
        import hashlib,zipfile,runtime_fetch
        with tempfile.TemporaryDirectory() as d, patch.object(install,'ROOT',Path(d)):
            root=Path(d)
            bundle=root/'studio_bundle'
            bundle.mkdir()
            path=root/'demo.zip'
            table={}
            with zipfile.ZipFile(path,'w') as z:
                for g in ('r2-rtx','refiner_backend','build_headers'):
                    entry=g+'/test'
                    z.writestr('custom_nodes/ComfyUI-dapao-TELA/studio_bundle/'+entry, b'ok')
                    table[entry]=hashlib.sha256(b'ok').hexdigest()
                z.writestr('custom_nodes/ComfyUI-dapao-TELA/install.py',b'unrelated')
            manifest=bundle/'runtime.sha256.json'
            with patch.object(runtime_fetch,'fetch',return_value=path) as fetch:
                manifest.write_text(json.dumps({**table,'build_headers/test':'0'*64}))
                with self.assertRaisesRegex(RuntimeError,'校验失败'):
                    install.ensure_rtx_files(root,True)
                self.assertFalse((bundle/'r2-rtx').exists())
                manifest.write_text(json.dumps(table))
                install.ensure_rtx_files(root,True)
                self.assertEqual((bundle/'r2-rtx/test').read_bytes(),b'ok')
                self.assertFalse((root/'install.py').exists())
                fetch.reset_mock()
                install.ensure_rtx_files(root,True)
                fetch.assert_not_called()
