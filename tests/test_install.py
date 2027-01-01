"""Offline installer contract, no GPU/model files/network required."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install
import runtime_fetch
import runtime_manager
import runtime_deps


class InstallerTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name).resolve()
        self.zip = self.home / "test.zip"
        # Exercise the legacy Git-only fallback independently of installed bundles.
        self.root = self.home / "git"
        self.root.mkdir()
        (self.root / "runtime_release.json").write_bytes((ROOT / "runtime_release.json").read_bytes())
        local = patch.object(install, "ROOT", self.root)
        local.start();self.addCleanup(local.stop)

    def test_offline_uses_hash_not_name(self):
        f = self.home / "cache.zip"
        f.write_bytes(b"verified")
        url = "https://github.com/owner/project/releases/download/v1/cache.zip"
        with patch.object(runtime_fetch, "_download") as download:
            self.assertEqual(f, runtime_fetch.fetch(url, runtime_fetch.sha(f), f, offline=True))
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                runtime_fetch.fetch(url, "0"*64, f, offline=True)
            self.assertEqual(f.read_bytes(), b"verified")
            download.assert_not_called()

    def test_no_unsolicited_endpoints(self):
        for u in ("http://github.com/f", "https://github.com.another.invalid/x",
                  "https://127.0.0.1/asset", "https://name@github.com/asset"):
            with self.assertRaises(RuntimeError):
                runtime_fetch.verify_url(u)

    def test_fresh_install_preserves_manual_root(self):
        folder=self.home/"runtime/bin"
        folder.mkdir(parents=True)
        (folder/"tela.exe").write_bytes(b"manual")
        (self.home/"active_runtime.json").write_text('{"active":{"name":"runtime"}}', "utf8")
        original = self.home/"dapao-tela.json"
        original.write_text('{"custom":true}', "utf8")
        with patch.object(install, "check_host") as probe:
            self.assertIn("保留", install.bootstrap(self.home))
            probe.assert_not_called()
        self.assertEqual(original.read_bytes(), b'{"custom":true}')

    def test_no_record_no_unverified_executable(self):
        folder=self.home/"runtime/bin"
        folder.mkdir(parents=True)
        (folder/"tela.exe").write_bytes(b"unknown")
        with patch.object(install,"verify") as verify:
            with self.assertRaisesRegex(RuntimeError, "不匹配"):
                install.bootstrap(self.home,offline=True)
            verify.assert_not_called()
        self.assertFalse((self.home/"active_runtime.json").exists())

    def test_archive_must_match(self):
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("bin/tela.exe", b"test")
        manifest = {"files":{"bin/tela.exe":hashlib.sha256(b"test").hexdigest()}}
        install.unpack(self.zip, self.home/"good", manifest)
        self.assertEqual((self.home/"good/bin/tela.exe").read_bytes(), b"test")
        manifest["files"]["bin/tela.exe"]="0"*64
        with self.assertRaisesRegex(ValueError,"校验"):
            install.unpack(self.zip,self.home/"bad",manifest)
        with self.assertRaisesRegex(ValueError,"文件列表"):
            install.unpack(self.zip,self.home/"bad2",{"files":{}})

    def test_archive_cannot_leave_stage(self):
        with zipfile.ZipFile(self.zip,"w") as z:
            z.writestr("../outside", b"test")
        with self.assertRaises(ValueError):
            install.unpack(self.zip,self.home/"bad",{"files":{"../outside":"0"*64}})
        self.assertFalse((self.home/"outside").exists())

    def test_refuse_unverified_ffmpeg(self):
        fake=self.home/"ffmpeg.exe"
        fake.write_bytes(b"not ffmpeg")
        with patch.dict(os.environ,{"TELA_FFMPEG":""}),patch.object(runtime_deps,"_tool_paths",return_value=[fake]),patch.object(runtime_deps.subprocess,"run") as run:
            self.assertIsNone(runtime_deps._find_tool(self.home,"ffmpeg"))
            run.assert_not_called()

    def test_upstream_classes_are_available_without_manual_install(self):
        names={"TelaFreeVRAM","TelaVideoRender","TelaAdvancedOptions"}
        for present in (set(), {"TelaVideoRender"}, names):
            fake=types.SimpleNamespace(NODE_CLASS_MAPPINGS={k:object() for k in present})
            spec=importlib.util.spec_from_file_location("dapao_test_pack",ROOT/"__init__.py")
            pkg=importlib.util.module_from_spec(spec)
            with patch.dict(sys.modules,{"nodes":fake,"dapao_test_pack":pkg}):
                spec.loader.exec_module(pkg)
                self.assertEqual(set(pkg.NODE_CLASS_MAPPINGS), names-present|{"DapaoMagi2OriginalStudio","DapaoMagi2OriginalRefine","DapaoTelaMagi2Refiner","DapaoTelaMagi2AutoStart","DapaoTelaMagi2Media","DapaoTelaMagi2Spark","DapaoTelaMagi2Generate","DapaoTelaMagi2Video","DapaoTelaMagi2Studio","DapaoTelaMagi2Refine"})
                if "TelaVideoRender" not in present:
                    video=pkg.NODE_CLASS_MAPPINGS["TelaVideoRender"]
                    self.assertEqual(video.INPUT_TYPES()["optional"]["server"][0],"TELA_SERVER")
                for key in ("DapaoMagi2OriginalStudio","DapaoMagi2OriginalRefine","DapaoTelaMagi2Refiner","DapaoTelaMagi2AutoStart", "DapaoTelaMagi2Media", "DapaoTelaMagi2Spark"):
                    self.assertIn("@炮老师的小课堂",pkg.NODE_DISPLAY_NAME_MAPPINGS[key])


if __name__=="__main__":
    unittest.main()
