import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts/boat/strip-codex-executor-url.py"
spec = importlib.util.spec_from_file_location("strip_codex", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class StripTest(unittest.TestCase):
    def test_removes_url_entry_inside_managed_block(self):
        text = ('[mcp_servers.computer]\ncommand = "x"\n\n[mcp_servers.executor_v2]\n'
                'url = "https://e/mcp?elicitation_mode=browser"\n\n# <<< end\n[plugins.a]\nenabled = true\n')
        out = mod.strip(text)
        self.assertNotIn("executor_v2", out)
        self.assertIn("[mcp_servers.computer]", out)
        self.assertIn("# <<< end", out)
        self.assertIn("[plugins.a]", out)

    def test_removes_url_entry_with_extra_keys(self):
        text = '[mcp_servers.executor_v2]\nurl = "u"\nenabled = true\n\n[mcp_servers.exa]\nurl = "e"\n'
        out = mod.strip(text)
        self.assertNotIn("executor_v2", out)
        self.assertIn('[mcp_servers.exa]\nurl = "e"', out)

    def test_keeps_stdio_entry(self):
        text = '[mcp_servers.executor_v2]\ncommand = "/x"\nargs = []\n'
        self.assertEqual(mod.strip(text), text)

    def test_leaves_other_url_servers_and_clean_file_alone(self):
        text = '[mcp_servers.exa]\nurl = "e"\n'
        self.assertEqual(mod.strip(text), text)

    def test_file_rewrite_is_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.toml"
            p.write_text('[mcp_servers.executor_v2]\nurl = "u"\n')
            import sys
            sys.argv = ["x", str(p)]
            self.assertEqual(mod.main(), 0)
            first = p.read_text()
            self.assertNotIn("executor_v2", first)
            self.assertEqual(mod.main(), 0)
            self.assertEqual(p.read_text(), first)


if __name__ == "__main__":
    unittest.main()
