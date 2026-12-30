"""Offline fixtures only. No service startup, external programs or actual downloads."""
from pathlib import Path
import hashlib
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import runtime_deps as deps


class DependenciesTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.archive = self.home / "example.zip"
        with zipfile.ZipFile(self.archive, "w") as fp:
            fp.writestr("src/tool.exe", b"synthetic")
            fp.writestr("src/LICENSE", b"license")
            fp.writestr("../escaped", b"unwanted")
        self.members = [
            ("src/tool.exe", "tool.exe", 9, hashlib.sha256(b"synthetic").hexdigest()),
            ("src/LICENSE", "LICENSE", 7, None),
        ]

    def extract(self):
        return deps._extract(self.home, "test", "https://example.invalid/example.zip",
                             deps.sha(self.archive), self.archive.stat().st_size, self.members, True)

    def test_extract_only_verified_members_then_use_cache(self):
        with patch.object(deps, "fetch", return_value=self.archive) as get:
            first = self.extract()
            self.assertEqual(self.extract(), first)
            get.assert_called_once()
            self.assertTrue(get.call_args.kwargs["offline"])
            self.assertEqual((first / "LICENSE").read_bytes(), b"license")
            self.assertEqual({p.name for p in first.iterdir()}, {"tool.exe", "LICENSE", "files.json"})
            self.assertFalse((self.home / "deps" / "escaped").exists())
            (first / "tool.exe").write_bytes(b"corrupted")
            with self.assertRaisesRegex(RuntimeError, "校验失败"):
                self.extract()
            self.assertEqual((first / "tool.exe").read_bytes(), b"corrupted")

    def test_incorrect_checksum_prevents_publication(self):
        self.members[0] = ("src/tool.exe", "tool.exe", 9, "0" * 64)
        with patch.object(deps, "fetch", return_value=self.archive):
            with self.assertRaisesRegex(RuntimeError, "校验不符"):
                self.extract()
        self.assertFalse((self.home / "deps" / "test").exists())

    def test_missing_member_prevents_publication(self):
        self.members[0] = ("src/unknown.dll", "unknown.dll", 4, None)
        with patch.object(deps, "fetch", return_value=self.archive):
            with self.assertRaisesRegex(RuntimeError, "归档内容异常"):
                self.extract()
        self.assertFalse((self.home / "deps" / "test").exists())

    def test_reuses_only_matching_dll_and_keeps_path_unchanged(self):
        dirs = [self.home / "old", self.home / "tested"]
        for root, data in zip(dirs, (b"other", b"valid")):
            root.mkdir()
            (root / deps.DLL).write_bytes(data)
        path_env = os.environ.get("PATH")
        with patch.object(deps, "_vc_runtime"), patch.object(deps, "_cuda_dirs", return_value=dirs), \
             patch.object(deps, "_media", return_value=(dirs[0]/"ffmpeg.exe", dirs[1]/"ffprobe.exe")), \
             patch.object(deps, "DLL_SIZE", 5), patch.object(deps, "DLL_SHA", hashlib.sha256(b"valid").hexdigest()), \
             patch.object(deps, "fetch") as get:
            result = deps.prepare_dependencies(self.home, offline=True)
            self.assertEqual(result["cuda_bin"], str(dirs[1]))
            self.assertEqual(result["ffmpeg_exe"], str(dirs[0] / "ffmpeg.exe"))
            self.assertEqual(result["ffprobe_exe"], str(dirs[1] / "ffprobe.exe"))
            self.assertEqual((dirs[0] / deps.DLL).read_bytes(), b"other")
            self.assertEqual(os.environ.get("PATH"), path_env)
            get.assert_not_called()

    def test_ffprobe_required_for_first_frame(self):
        with patch.object(deps, "_find_tool", side_effect=[self.home / "ffmpeg.exe", None]), \
             patch.object(deps, "_extract", return_value=self.home / "tools") as extract:
            self.assertEqual(deps._media(self.home, offline=True),
                             (self.home / "tools/ffmpeg.exe", self.home / "tools/ffprobe.exe"))
            extract.assert_called_once()
            self.assertTrue(extract.call_args.args[-1])

    def test_no_cwd_search_in_empty_or_relative_path_segments(self):
        with patch.dict(os.environ, {"PATH": os.pathsep.join(["", ".", "bin", str(self.home)])}):
            self.assertEqual(list(deps._path_dirs()), [self.home])

    def test_missing_vc_stops_before_network(self):
        with patch.object(deps, "_vc_runtime", side_effect=RuntimeError("vc")), \
             patch.object(deps, "fetch") as get:
            with self.assertRaisesRegex(RuntimeError, "vc"):
                deps.prepare_dependencies(self.home)
            get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
