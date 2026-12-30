from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from spark import DapaoTelaMagi2Spark


class SwitchTests(unittest.TestCase):
    def test_values(self):
        node = DapaoTelaMagi2Spark()
        self.assertEqual(node.value(True), ("on",))
        self.assertEqual(node.value(False), ("off",))
        self.assertEqual(node.value(), ("on",))

    def test_no_implicit_fallback(self):
        with self.assertRaises(ValueError):
            DapaoTelaMagi2Spark().value("off")
