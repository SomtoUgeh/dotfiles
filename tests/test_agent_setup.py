#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["tree-sitter==0.25.2", "tree-sitter-bash==0.25.1", "tomlkit==0.13.3", "PyYAML==6.0.3"]
# ///
"""Regression tests for shared agent hooks and local configuration updates."""

import importlib.util
import io
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import tomlkit
import yaml

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parent.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, REPO / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = load("guard", "agents/shared/hooks/git_guard.py")
ripple = load("ripple", "agents/skills/shaping/shaping-ripple.py")
setup = load("setup", "scripts/sync_agent_config.py")
validator = load("validator", "agents/skills/create-agent-skills/scripts/quick_validate.py")
roles = load("roles", "scripts/sync_agent_roles.py")

# Skills that an upstream repository owns (emilkowalski/skills). Their length
# is upstream's choice, and a local split would conflict with each update.
UPSTREAM_LENGTH = {"emil-design-eng"}
LENGTH_RULE = "move conditional detail into references"


class RoleTests(unittest.TestCase):
    def test_tracked_roles_match_canonical_prompts(self):
        self.assertEqual(roles.sync(REPO, check=True), [])

    def test_native_settings_survive_regeneration_and_check_is_read_only(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            source = repo / "agents/shared/roles"
            source.mkdir(parents=True)
            (source / "_common.md").write_text("Respect the assigned scope.\n")
            (source / "example.md").write_text('---\ndescription: "Answer a specific question: with evidence."\n---\nKeep `\\paths` and "quotes" intact.\n')
            originals = {
                "codex": '# local policy\nname = "example"\ndescription = "old"\nmodel = "chosen-model"\nsandbox_mode = "read-only"\ndeveloper_instructions = "old"\n',
                "claude": '---\nname: example\ndescription: old\nmodel: inherit\ntools: Read, Grep\n---\nold\n',
                "opencode": '---\ndescription: old\nmode: subagent\npermissions:\n  - action: edit\n    resource: "*"\n    effect: deny\n---\nold\n',
            }
            paths = {}
            for harness, content in originals.items():
                path = repo / "agents" / harness / "agents" / ("example.toml" if harness == "codex" else "example.md")
                path.parent.mkdir(parents=True)
                path.write_text(content)
                paths[harness] = path
            self.assertEqual(len(roles.sync(repo, check=True)), 3)
            self.assertEqual({key: path.read_text() for key, path in paths.items()}, originals)
            self.assertEqual(len(roles.sync(repo)), 3)
            expected = 'Respect the assigned scope.\n\nKeep `\\paths` and "quotes" intact.\n'
            for harness, path in paths.items():
                with self.subTest(harness=harness):
                    if harness == "codex":
                        before = tomlkit.parse(originals[harness])
                        after = tomlkit.parse(path.read_text())
                        self.assertEqual(after.pop("developer_instructions"), expected)
                        before.pop("developer_instructions")
                        self.assertIn("# local policy", path.read_text())
                    else:
                        before, _ = roles.markdown_parts(originals[harness])
                        after, body = roles.markdown_parts(path.read_text())
                        self.assertEqual(body, expected.strip())
                    before.pop("description")
                    self.assertEqual(after.pop("description"), "Answer a specific question: with evidence.")
                    self.assertEqual(after, before)
            self.assertEqual(roles.sync(repo), [])

    def test_invalid_source_does_not_write_any_native_file(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            source = repo / "agents/shared/roles"
            source.mkdir(parents=True)
            (source / "_common.md").write_text("Shared constraints.\n")
            (source / "a.md").write_text("---\ndescription: Valid\n---\nNew body.\n")
            (source / "z.md").write_text("---\ndescription: [invalid\n---\nBody.\n")
            originals = {}
            for harness in ("claude", "codex", "opencode"):
                path = repo / "agents" / harness / "agents" / ("a.toml" if harness == "codex" else "a.md")
                path.parent.mkdir(parents=True)
                content = 'description = "old"\ndeveloper_instructions = "old"\n' if harness == "codex" else '---\ndescription: old\n---\nold\n'
                path.write_text(content)
                originals[path] = content
            with self.assertRaises(yaml.YAMLError):
                roles.sync(repo)
            self.assertEqual({path: path.read_text() for path in originals}, originals)


class GuardTests(unittest.TestCase):
    def test_destructive_commands_in_compounds_and_wrappers(self):
        commands = [
            "git restore --staged a && git reset --hard",
            "git checkout -b safe; git clean -fd",
            "rm -rf node_modules; git reset --hard",
            "rm -rf node_modules important", "rm -rf node_modules/../src",
            "rm -rf /tmp/../home/user", "rm --recursive --force src",
            "git -C '/repo with spaces' reset --hard",
            "git --git-dir=/repo/.git reset --merge",
            "env FOO=bar command git -c color.ui=auto reset --hard",
            "bash -lc 'git reset --hard'", "eval 'git reset --hard'",
            'printf "%s" "$(git reset --hard)"',
            "git restore -SW a", "git branch -df old", "git branch -D old",
            "git push origin +HEAD:main", "git push --force origin main",
            "git stash clear", "git rm tracked", "git checkout HEAD -- tracked",
            "git push https://github.com/SomtoUgeh/dotfiles.git HEAD:main",
            "GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null git -c credential.helper='!gh auth git-credential' push https://github.com/SomtoUgeh/dotfiles.git HEAD:main",
            "git remote set-url origin https://github.com/SomtoUgeh/dotfiles.git",
            "git clone https://gist.github.com/abc.git",
        ]
        for command in commands:
            with self.subTest(command=command):
                self.assertTrue(guard.check_destructive(command)[0])

    def test_safe_commands_and_literal_text(self):
        commands = [
            "git status", "git restore --staged a", "git restore -S a",
            "git checkout -b feature", "git branch -d merged",
            "git push --force-with-lease", "git clean -fdn", "git rm --cached a",
            "rm -rf node_modules .next dist/ /tmp/safe-test",
            'printf "%s" "git reset --hard"', "echo 'rm -rf important'",
            "cat <<'EOF'\ngit reset --hard\nEOF\n", "command -v git",
        ]
        for command in commands:
            with self.subTest(command=command):
                self.assertFalse(guard.check_destructive(command)[0])

    def test_shell_grammar_does_not_hide_or_invent_a_command(self):
        allowed = [
            "time git status", "for ((i=0;i<3;i++)); do git show HEAD~$i --stat; done",
            's=$(gh run list); case "$s" in completed*) echo ok;; esac; git log -1',
            "S=/tmp/work; rm -rf $S/old", "cd /tmp/work && rm -rf out", "rm -rf /tmp/work/{old,new}",
            "rm -rf dist/{web,api} /tmp/run-2026-12-25T05:30:00",
        ]
        refused = [
            "time git reset --hard", "timeout 5 git reset --hard", "f() { git stash clear; }; f",
            "case x in x*) git clean -fd;; esac", "cat <<E\n$(git reset --hard)\nE",
            "S=/tmp/work; read S; rm -rf $S/old", "cd /tmp/work; rm -rf out",
            "cd /tmp/work && cd /home/user && rm -rf out", "cd /tmp/work || true && rm -rf out",
            "(cd /tmp/work) && rm -rf out", "cd /tmp/work && rm -rf ~/work", "rm -rf /tmp/work/{..,x}",
            "S=/tmp/work; bash -c 'rm -rf $S/old'", "S=/tmp/work; S=/home bash -c 'rm -rf $S/user'",
            "S=/tmp/work; (( S = 0 )); rm -rf $S/old", "S=/tmp/work; builtin read S; rm -rf $S/old",
            "rm -rf $S/old; S=/tmp/work", r"rm -rf $'/tmp/work/\x2e\x2e/\x2e\x2e/home'",
            "coproc git reset --hard", "timeout --signal KILL 10 git reset --hard",
            "coproc NAME { git reset --hard; }", "coproc cd /tmp/work && rm -rf out",
            "cd /tmp/work && env -C /home/user rm -rf out", "rm -rf /tmp/{,work}", "S=/tmp/work; rm -rf $S:h",
            "cat <<E\n`git reset --hard`\nE",
            "echo \"<<'E'\"\ngit reset --hard\nx=${(f)y}\nE", "true && " * 3000 + "git reset --hard",
        ]
        for commands, expected in ((allowed, False), (refused, True)):
            for command in commands:
                with self.subTest(command=command):
                    self.assertEqual(guard.check_destructive(command, "/home/user")[0], expected)

    def test_forced_branch_delete_needs_the_work_in_origin_main(self):
        script = """
        git init -q -b main . && git config user.name test && git config user.email test@example.com
        git config commit.gpgsign false && echo 1 > a && git add a && git commit -qm start
        git branch open && git checkout -q -b merged && echo 2 > b && git add b && git commit -qm one
        git checkout -q open && echo x > c && git add c && git commit -qm open
        git checkout -q main && git merge -q --squash merged && git commit -qm squash
        """
        allowed = ["git branch -D merged", "git fetch origin main && git branch -D merged"]
        refused = [
            "git branch -D open", "git branch -D merged open", "git branch -D missing", "git branch -D $B",
            "git --git-dir=/x branch -D merged", "GIT_DIR=/x git branch -D merged",
            "git checkout merged && git commit -am x && git checkout main && git branch -D merged",
            "git update-ref refs/heads/merged open; git branch -D merged", "echo open | xargs git branch -D",
            "git branch -M open merged && git branch -D merged",
            "git checkout -B merged open && git checkout main && git branch -D merged",
            "cp -a /x y; cd y; git branch -D merged", "bash -c 'git branch -D merged'",
            "env -C /x git branch -D merged", "echo x > $F; git branch -D merged",
            "git fetch --refmap=+refs/heads/open:refs/heads/merged . open && git branch -D merged",
            "cat .git/refs/heads/open > .git/refs/heads/merged && git branch -D merged",
            "cat <<E\n`git branch -M open merged`\nE\ngit branch -D merged",
        ]
        with tempfile.TemporaryDirectory() as directory:
            subprocess.run(["bash", "-ec", script], cwd=directory, check=True, capture_output=True)
            # origin/main is unknown, then it is known but does not have the work yet.
            self.assertTrue(guard.check_destructive("git branch -D merged", directory)[0])
            subprocess.run(["git", "update-ref", "refs/remotes/origin/main", "main~1"], cwd=directory, check=True)
            self.assertTrue(guard.check_destructive("git branch -D merged", directory)[0])
            subprocess.run(["git", "update-ref", "refs/remotes/origin/main", "main"], cwd=directory, check=True)
            for commands, expected in ((allowed, False), (refused, True)):
                for command in commands:
                    with self.subTest(command=command):
                        self.assertEqual(guard.check_destructive(command, directory)[0], expected)
            # Without a folder, as from OpenCode, the branch cannot be checked.
            self.assertTrue(guard.check_destructive("git branch -D merged")[0])

    def test_admin_merge_and_alchemy_nuke(self):
        refused = [
            "gh pr merge 12 --squash --admin", "gh pr merge --admin=true 12", "gh pr merge 12 --admin=1", "gh pr merge 12 --admin=True",
            "gh pr -R o/r merge 12 --admin",
            "cd /tmp/x && GH_TOKEN=x gh pr merge 12 --admin", "bash -lc 'gh pr merge 12 --admin'",
            "echo 12 | xargs gh pr merge --admin", 'echo "$(gh pr merge 12 --admin)"',
            "alchemy nuke", "alchemy unsafe nuke --yes", "alchemy --profile icb unsafe nuke",
            "pnpm exec alchemy unsafe nuke", "pnpm --filter api exec alchemy nuke", "npx alchemy@2.0.0 nuke",
            "bunx alchemy nuke", "./node_modules/.bin/alchemy nuke", "op run -- pnpm exec alchemy nuke",
            "sudo alchemy nuke",
            "yarn workspace api alchemy nuke", "xargs -n 1 pnpm -C apps/api alchemy unsafe --stage dev nuke", "alchemy nuke; x=${(f)y}", "gh pr merge 12 --admin; x=${(f)y}",
        ]
        allowed = [
            "echo gh pr merge --admin", "echo 'gh pr merge 12 --admin'", "echo alchemy nuke", 'echo "alchemy unsafe nuke"',
            "cat <<'E'\ngh pr merge --admin\nalchemy nuke\nE", "rg 'alchemy nuke' docs", "git commit -m 'block alchemy nuke'",
            "gh pr merge 12 --squash", "gh pr merge 12 --auto", "gh pr merge 12 --admin=false", "gh pr view 12",
            "gh pr create --title 'refuse gh pr merge --admin'", "alchemy deploy --stage icb_dev",
            "pnpm exec alchemy plan", "pnpm add alchemy", "echo 12 | xargs gh pr view", "xargs echo alchemy nuke",
            "git ls-files -z | xargs -0 grep -n -e alchemy -e nuke", "alchemy deploy --stage nuke",
            "gh pr create --title merge --body '--admin'", "gh pr merge 12 --body '--admin'", "pnpm test -- alchemy nuke",
        ]
        for commands, expected in ((refused, True), (allowed, False)):
            for command in commands:
                with self.subTest(command=command):
                    self.assertEqual(guard.check_destructive(command, "/home/user")[0], expected)

    def test_antigravity_payload_and_answer(self):
        hook = json.loads((REPO / "agents/antigravity/hooks.json").read_text())["git-guard"]["PreToolUse"][0]
        self.assertEqual(hook["matcher"], "run_command")
        # The command that Antigravity runs, with the hook folder of this checkout.
        folder = shlex.quote(str(Path(guard.__file__).parent))
        command_line = hook["hooks"][0]["command"].replace("~/.gemini/hooks", folder)

        def answer(payload):
            text = payload if isinstance(payload, str) else json.dumps(payload)
            result = subprocess.run(["sh", "-c", command_line], input=text, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        def call(command, name="run_command", **args):
            # The prompt can name a refused command. Only the command line counts.
            return {"toolCall": {"id": "1", "name": name, "args": {"CommandLine": command, **args}}, "cwd": "/home/user",
                    "hookEventName": "PreToolUse", "lastUserInput": "git reset --hard; alchemy nuke"}

        for command in ("git reset --hard", "gh pr merge 1 --admin", "pnpm exec alchemy unsafe nuke"):
            with self.subTest(command=command):
                denied = answer(call(command))
                self.assertEqual(sorted(denied), ["decision", "reason"])
                self.assertEqual(denied["decision"], "deny")
                self.assertTrue(denied["reason"].startswith("BLOCKED: "))
        for payload in (call("git status"), call("echo gh pr merge --admin"), call("echo alchemy nuke"),
                        call("git reset --hard", name="view_file")):
            with self.subTest(payload=payload):
                self.assertEqual(answer(payload), {})
        for payload in ("[]", "not json", "{}"):
            with self.subTest(payload=payload):
                self.assertEqual(answer(payload)["decision"], "deny")

    def test_antigravity_uses_the_folder_of_the_command(self):
        def folder(**args):
            return guard.from_antigravity({"cwd": "/repo", "toolCall": {"name": "run_command", "args": args}})["cwd"]

        self.assertEqual([folder(), folder(Cwd="/other"), folder(Cwd="app")], ["/repo", "/other", "/repo/app"])

    def test_a_timeout_refuses_the_command_in_each_answer_format(self):
        for options, code in (([], 2), (["--antigravity"], 0)):
            with self.subTest(options=options), mock.patch.object(sys, "argv", ["git_guard.py", *options]), \
                    mock.patch.object(sys, "stdout", io.StringIO()) as out, \
                    mock.patch.object(sys, "stderr", io.StringIO()) as err, self.assertRaises(SystemExit) as stop:
                guard._timeout_handler(None, None)
            self.assertEqual(stop.exception.code, code)
            self.assertIn("timed out", json.loads(out.getvalue())["reason"] if options else err.getvalue())

    def test_a_failure_of_the_guard_refuses_the_command(self):
        def fail(*_):
            raise RecursionError

        for command, expected in (("git status", 2), ("ls", 0)):
            payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
            with self.subTest(command=command), mock.patch.object(guard, "check_destructive", fail), \
                    mock.patch.object(sys, "stdin", io.StringIO(payload)), mock.patch.object(sys, "stderr", io.StringIO()):
                self.assertEqual(guard.main(), expected)

    def test_runtime_payloads(self):
        for name, key in [("Bash", "command"), ("bash", "command"), ("shell", "cmd"), ("exec_command", "cmd")]:
            self.assertEqual(guard.extract_command({"tool_name": name, "tool_input": {key: "git status"}}), "git status")
        self.assertEqual(guard.extract_command({"tool_name": "Read", "tool_input": {"command": "git reset --hard"}}), "")

    def test_invalid_payload_is_visible(self):
        result = subprocess.run([sys.executable, guard.__file__], input="[]", text=True, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid hook payload", result.stderr)

    def test_partial_single_quoted_unclosed_substitution_is_literal(self):
        commands = [
            "git log -S'icb${'",
            "git log --oneline -S'icb${' -- apps/api/src | head -20; git status",
        ]
        for command in commands:
            with self.subTest(command=command):
                start = time.monotonic()
                blocked, reason = guard.check_destructive(command)
                self.assertFalse(blocked, reason)
                self.assertLess(time.monotonic() - start, 1.0)

    def test_double_quoted_unclosed_substitution_fails_closed(self):
        start = time.monotonic()
        self.assertFalse(guard.check_destructive('echo "a${"')[0])
        self.assertLess(time.monotonic() - start, 1.0)
        start = time.monotonic()
        self.assertTrue(guard.check_destructive('git log "a${"')[0])
        self.assertLess(time.monotonic() - start, 1.0)

    def test_partial_single_quotes_hide_destructive_text(self):
        self.assertFalse(guard.check_destructive("foo='$(git reset --hard)'")[0])
        self.assertTrue(guard.check_destructive('foo="$(git reset --hard)"')[0])

    def test_quote_tracking_handles_adjacent_quoted_text(self):
        self.assertFalse(guard.check_destructive('git log --grep="it\'s fine"')[0])
        self.assertTrue(guard.check_destructive("x=\"foo'$(git reset --hard)'\"")[0])
        self.assertTrue(guard.check_destructive("git log --grep=\"a\\\"b'$(git reset --hard)'\"")[0])
        self.assertTrue(guard.check_destructive("echo 'a'$(git reset --hard)'b'")[0])

    def test_whole_double_quoted_apostrophes_are_benign(self):
        commands = [
            'git commit -m "it\'s a fix"',
            'git commit -m "don\'t touch the cache"',
            'git stash push -m "it\'s temporary"',
            'git tag -a v1.0 -m "it\'s alive"',
        ]
        for command in commands:
            with self.subTest(command=command):
                self.assertFalse(guard.check_destructive(command)[0])
        self.assertTrue(guard.check_destructive("git commit -m \"a'$(git reset --hard)'b\"")[0])
        self.assertFalse(guard.check_destructive("echo \"a\"'$(git reset --hard)'")[0])
        self.assertTrue(guard.check_destructive("echo \"a\"$(git reset --hard)'b'")[0])

    def test_whole_double_quoted_apostrophe_does_not_fail_subprocess(self):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": 'git commit -m "it\'s a fix"'}})
        result = subprocess.run([sys.executable, guard.__file__], input=payload, text=True, capture_output=True, timeout=2)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_trailing_backslash_completes_cleanly(self):
        self.assertFalse(guard.check_destructive("echo a\\")[0])

    def test_unclosed_substitution_does_not_hang_subprocess(self):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git log -S'icb${'"}})
        start = time.monotonic()
        result = subprocess.run([sys.executable, guard.__file__], input=payload, text=True, capture_output=True, timeout=2)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(time.monotonic() - start, 2.0)


class RippleTests(unittest.TestCase):
    def test_edit_and_multi_file_patch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "shape with spaces.md").write_text("---\nshaping: true\n---\n")
            patch = "*** Begin Patch\n*** Update File: ordinary.md\n*** Move to: shape with spaces.md\n*** Delete File: gone.md\n*** End Patch"
            payload = {"tool_name": "apply_patch", "cwd": directory, "tool_input": {"command": patch}}
            self.assertEqual(ripple.changed_paths(payload), [root / "ordinary.md", root / "shape with spaces.md"])
            for tool_input in [{"command": patch}, {"patchText": patch.replace("\n", "\r\n")}, {"file_path": "shape with spaces.md"}, {"filePath": "shape with spaces.md"}]:
                result = subprocess.run([sys.executable, ripple.__file__], input=json.dumps({"cwd": directory, "tool_input": tool_input}), text=True, capture_output=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn("Ripple check", result.stderr)

    def test_non_shaping_and_missing_files_are_quiet(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "ordinary.md").write_text("ordinary\n")
            for path in ["ordinary.md", "missing.md", "source.py"]:
                result = subprocess.run([sys.executable, ripple.__file__], input=json.dumps({"cwd": directory, "tool_input": {"file_path": path}}), text=True, capture_output=True)
                self.assertEqual((result.returncode, result.stderr), (0, ""))


class SkillTests(unittest.TestCase):
    def test_codex_agent_toml(self):
        agents = sorted((REPO / "agents/codex/agents").glob("*.toml"))
        self.assertTrue(agents)
        for agent in agents:
            with self.subTest(agent=agent.name):
                parsed = tomlkit.parse(agent.read_text())
                self.assertTrue(parsed.get("developer_instructions"))

    def test_library_frontmatter_and_local_links(self):
        skills = sorted((REPO / "agents/skills").glob("*/SKILL.md"))
        self.assertTrue(skills)
        for skill in skills:
            with self.subTest(skill=skill.parent.name):
                valid, message = validator.validate_skill(skill.parent)
                if skill.parent.name in UPSTREAM_LENGTH:
                    others = [line for line in message.splitlines() if line.startswith("- ") and LENGTH_RULE not in line]
                    self.assertEqual(others, [], message)
                else:
                    self.assertTrue(valid, message)

    def test_yaml_and_link_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            skill = Path(directory) / "example"
            skill.mkdir()
            entry = skill / "SKILL.md"
            entry.write_text("---\nname: example\ndescription: >\n  Valid folded YAML.\n---\n````markdown\n```python\n[Fake](missing.md)\n```\n````\n")
            self.assertTrue(validator.validate_skill(skill)[0])
            entry.write_text("---\nname: example\ndescription: Good description\n---\n`![what changed](/abs/path.png)` and `` `[fake](missing.md)` ``\n")
            self.assertTrue(validator.validate_skill(skill)[0])
            entry.write_text("---\nname: example\ndescription: Good description\n---\n[`/ketchup`](missing.md)\n")
            self.assertIn("linked local resource", validator.validate_skill(skill)[1])
            entry.write_text("---\nname: example\ndescription: [invalid\n---\n")
            self.assertFalse(validator.validate_skill(skill)[0])
            entry.write_text("---\nname: example\ndescription: Good description\n---\n[Real](missing.md)\n")
            self.assertIn("linked local resource", validator.validate_skill(skill)[1])


class ConfigTests(unittest.TestCase):
    def test_shaping_hook_commands_do_not_run_from_a_skill_folder(self):
        settings = json.loads((REPO / "agents/claude/settings.json").read_text())
        command = settings["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
        self.assertEqual(command, "${HOME}/.claude/hooks/shaping/shaping-ripple.sh")
        repo = Path("/tmp/agent home/dotfiles")
        expected = "'/tmp/agent home/dotfiles/agents/skills/shaping/shaping-ripple.sh'"
        template = json.loads((REPO / "agents/codex/hooks.json").read_text())
        codex = template["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
        self.assertEqual(setup.resolve_hook_command(codex, repo), expected)
        self.assertEqual(setup.resolve_hook_command("${DOTFILES_DIR}/agents/skills/shaping/shaping-ripple.sh", repo), expected)
        rendered = json.dumps(setup.render_hooks(REPO))
        self.assertNotIn("${", rendered)
        self.assertNotIn(".agents/skills", rendered)

    def test_server_with_another_transport_gets_nothing_from_the_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".codex/config.toml"
            config.parent.mkdir()
            config.write_text('[mcp_servers.executor_v2]\ncommand = "/usr/local/bin/wrapper"\nargs = []\n\n'
                              '[mcp_servers.context7]\ncommand = "/usr/local/bin/context7"\n\n'
                              '[mcp_servers.playwright]\nurl = "http://127.0.0.1:1/mcp"\n')
            setup.sync(home, REPO)
            servers = tomlkit.parse(config.read_text())["mcp_servers"]
            self.assertEqual(dict(servers["executor_v2"]), {"command": "/usr/local/bin/wrapper", "args": []})
            # The default has `env_http_headers` beside `url`. Codex refuses both in a stdio server.
            self.assertEqual(dict(servers["context7"]), {"command": "/usr/local/bin/context7"})
            self.assertEqual(dict(servers["playwright"]), {"url": "http://127.0.0.1:1/mcp"})
            self.assertNotIn("cloudflare", servers)

    def test_retired_direct_servers_are_removed_and_never_seeded(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".codex/config.toml"
            config.parent.mkdir()
            config.write_text('[mcp_servers.cloudflare]\nurl = "https://mcp.cloudflare.com/mcp"\n\n'
                              '[mcp_servers.context7]\nurl = "https://mcp.context7.com/mcp"\n\n'
                              '[mcp_servers.context7.env_http_headers]\nCONTEXT7_API_KEY = "CONTEXT7_API_KEY"\n\n'
                              '[mcp_servers.playwright]\nargs = ["@playwright/mcp@latest"]\ncommand = "npx"\n\n'
                              '[mcp_servers.posthog]\nurl = "https://mcp.posthog.com/mcp"\n\n'
                              '[mcp_servers.computer]\ncommand = "/usr/bin/python3"\n')
            setup.sync(home, REPO)
            servers = tomlkit.parse(config.read_text())["mcp_servers"]
            # Old seeded copies go; a server pointed somewhere else and unrelated servers stay.
            self.assertEqual(sorted(servers), ["computer", "posthog"])
            setup.sync(home, REPO)
            self.assertEqual(sorted(tomlkit.parse(config.read_text())["mcp_servers"]), ["computer", "posthog"])
            fresh = Path(directory) / "fresh"
            setup.sync(fresh, REPO) if (fresh / ".codex").mkdir(parents=True) is None else None
            self.assertNotIn("mcp_servers", tomlkit.parse((fresh / ".codex/config.toml").read_text()))

    def test_duplicate_plugin_skills_are_disabled_by_path_after_upgrade(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            cache = home / ".codex/plugins/cache/openai-curated-remote"
            def skill(plugin, version, name):
                path = cache / plugin / version / "skills" / name / "SKILL.md"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"---\nname: {name}\ndescription: Fixture\n---\n")
                return path
            duplicates = [skill("build-web-apps", "1", "react-best-practices"),
                          skill("build-web-apps", "1", "stripe-best-practices"),
                          skill("product-design", "1", "image-to-code")]
            retained = [skill("stripe", "1", "stripe-best-practices"),
                        skill("build-web-apps", "1", "frontend-app-builder"),
                        skill("product-design", "1", "ideate")]
            config = tomlkit.parse('[plugins."build-web-apps@test"]\nenabled = true\n')
            setup.seed_skill_choices(config, home)
            setup.seed_skill_choices(config, home)
            entries = config["skills"]["config"]
            self.assertEqual({entry["path"] for entry in entries}, {str(path) for path in duplicates})
            self.assertTrue(all(entry["enabled"] is False for entry in entries))
            self.assertTrue(config["plugins"]["build-web-apps@test"]["enabled"])
            self.assertTrue(all(str(path) not in {entry["path"] for entry in entries} for path in retained))
            upgraded = skill("build-web-apps", "2", "stripe-best-practices")
            setup.seed_skill_choices(config, home)
            self.assertEqual(len(entries), 4)
            self.assertIn(str(upgraded), {entry["path"] for entry in entries})
            self.assertEqual(tomlkit.parse(tomlkit.dumps(config)), config)

    def test_skill_sync_preserves_explicit_choices(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = tomlkit.document()
            setup.seed_skill_choices(config, home)
            self.assertNotIn("skills", config)
            path = home / ".codex/plugins/cache/market/product-design/1/skills/image-to-code/SKILL.md"
            path.parent.mkdir(parents=True)
            path.touch()
            config["skills"] = {"config": [{"path": str(path), "enabled": True},
                                           {"name": "unrelated", "enabled": False}]}
            setup.seed_skill_choices(config, home)
            self.assertEqual(len(config["skills"]["config"]), 2)
            self.assertTrue(config["skills"]["config"][0]["enabled"])

    def test_preserves_local_settings_custom_hooks_and_is_idempotent(self):
        with tempfile.TemporaryDirectory(prefix="agent test '") as directory:
            home = Path(directory)
            config = home / ".codex/config.toml"
            config.parent.mkdir()
            config.write_text('# local choice\nmodel = "chosen-model"\nnotify = ["/valid/local/notifier"]\n[features]\nmulti_agent = false\n[hooks]\ntrusted = ["local-hash"]\n')
            custom = {"matcher": "Bash", "hooks": [{"type": "command", "command": "custom-command"}]}
            old = {"hooks": {"PreToolUse": [custom], "Stop": [{"hooks": [{"command": '"${HOME}/.local/bin/plannotator"'}]}]}}
            (config.parent / "hooks.json").write_text(json.dumps(old))
            self.assertEqual(len(setup.sync(home, REPO)), 2)
            parsed = tomlkit.parse(config.read_text())
            self.assertEqual(parsed["model"], "chosen-model")
            self.assertFalse(parsed["features"]["multi_agent"])
            self.assertEqual(parsed["hooks"]["trusted"], ["local-hash"])
            self.assertEqual(parsed["notify"], ["/valid/local/notifier"])
            self.assertIn("# local choice", config.read_text())
            hooks = json.loads((config.parent / "hooks.json").read_text())
            self.assertIn(custom, hooks["hooks"]["PreToolUse"])
            self.assertNotIn("Stop", hooks["hooks"])
            self.assertEqual(setup.sync(home, REPO), [])
            self.assertEqual(config.stat().st_mode & 0o777, 0o600)
            self.assertEqual(len(list(config.parent.glob("*.backup.*"))), 2)

    def test_check_mode_and_invalid_input_do_not_write(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            self.assertEqual(len(setup.sync(home, REPO, check=True)), 2)
            self.assertFalse((home / ".codex").exists())
            (home / ".codex").mkdir()
            (home / ".codex/hooks.json").write_text("invalid")
            with self.assertRaises(json.JSONDecodeError):
                setup.sync(home, REPO)
            self.assertFalse((home / ".codex/config.toml").exists())

    def test_symlink_migration_does_not_modify_source(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            source = home / "source.toml"
            source.write_text('model = "mine"\n')
            (home / ".codex").mkdir()
            target = home / ".codex/config.toml"
            target.symlink_to(source)
            setup.sync(home, REPO)
            self.assertFalse(target.is_symlink())
            self.assertEqual(source.read_text(), 'model = "mine"\n')

    def test_missing_obsolete_notify_is_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / ".codex").mkdir()
            target = home / ".codex/config.toml"
            target.write_text('notify = ["${HOME}/.codex/plugins/cache/openai-bundled/computer-use/old/client"]\n')
            setup.sync(home, REPO)
            self.assertNotIn("notify", tomlkit.parse(target.read_text()))


if __name__ == "__main__":
    unittest.main()
