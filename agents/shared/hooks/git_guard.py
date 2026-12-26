#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["tree-sitter==0.25.2", "tree-sitter-bash==0.25.1"]
# ///
"""Inspect literal destructive shell commands; this tripwire is not a sandbox.

Checks every command, including substitutions. Aliases, computed commands and
code in other interpreters still require the harness's permission boundary.

Each refusal names the safe way to do the same work, because an agent that only
reads "BLOCKED" tries again with a different spelling.
"""

import json
import posixpath
import re
import signal
import subprocess
import sys
from dataclasses import dataclass
from functools import cached_property

import tree_sitter_bash
from tree_sitter import Language, Node, Parser

ANTIGRAVITY = "--antigravity"
PARSER = Parser(Language(tree_sitter_bash.language()))

BUILD_DIRS = {"node_modules", ".next", "dist", "build", "__pycache__",
              ".pytest_cache", ".mypy_cache", "target", ".gradle", ".cache"}
GITHUB_HTTPS = re.compile(r"^https://(?:github\.com|gist\.github\.com)(?:[/:?]|$)", re.I)
NAMES_DANGER = re.compile(r"\b(?:git|rm|eval|nuke)\b|--admin\b")
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
# Each wrapper with its options that take a value.
WRAPPERS = {
    "command": set(), "builtin": set(), "exec": {"-a"}, "noglob": set(), "time": {"-f", "-o"}, "nohup": set(),
    "coproc": set(), "setsid": set(), "nice": {"-n", "--adjustment"}, "env": {"-u", "--unset", "-C", "--chdir"},
    "sudo": {"-u", "--user", "-g", "--group", "-C"}, "timeout": {"-k", "--kill-after", "-s", "--signal"},
}
# These leave the folder and the shell of a command as they are. Each other wrapper can change one of them.
PLAIN_WRAPPERS = {"command", "noglob", "time"}
# Commands that start the program named in their arguments, each with its options that take a value.
LAUNCHERS = {
    "npx": {"-p", "--package", "-w", "--workspace"}, "pnpx": {"--package"}, "bunx": {"-p", "--package"},
    "pnpm": {"-C", "--dir", "-F", "--filter", "--package"}, "npm": {"-w", "--workspace", "--prefix", "--package"},
    "yarn": {"--cwd", "-p", "--package", "workspace"}, "bun": {"--cwd", "-F", "--filter"},
    "op": {"--env-file", "--environment", "--account", "--config"},
    "xargs": {"-a", "--arg-file", "-d", "--delimiter", "-E", "-I", "-L", "--max-lines", "-n", "--max-args", "-P",
              "--max-procs", "-s", "--max-chars"},
}
LAUNCH_VERBS = {"exec", "dlx", "run", "x"}
GH_VALUES = {"-R", "--repo", "-A", "--author-email", "-b", "--body", "-F", "--body-file", "-t", "--subject",
             "--match-head-commit"}
GH_ADMIN_FLAG = re.compile(r"--admin(?:=(?:1|t|T|true|True|TRUE))?")
ALCHEMY_VALUES = {"--profile", "--stage", "--env-file", "--config", "-c"}
# Commands that run other text in this shell, so they can change any variable and the folder.
RUNS_TEXT = {"eval", "source", "."}

# What may stand beside `git branch -D`: nothing here can give a branch new work or change which repo is meant.
QUIET = {"echo", "printf", "cd", "true", "false", ":", "test", "[", "head", "tail", "cat", "grep", "rg", "wc", "sort",
         "uniq", "cut", "tr", "ls", "sleep", "pwd", "exit", "date", "jq"}
QUIET_GIT = {"status", "log", "show", "diff", "ls-remote", "merge-base", "merge-tree", "rev-parse", "rev-list", "cherry",
             "for-each-ref", "show-ref", "ls-files", "ls-tree", "cat-file", "grep", "describe"}
QUIET_BRANCH = re.compile(r"-[dDvarql]+|--(?:delete|list|all|remotes|show-current|quiet|merged|no-merged|contains|format|sort)"
                          r"(?:=.*)?", re.S)

QUIET_FETCH = {"-q", "--quiet", "-v", "--verbose", "-p", "--prune", "--all", "-t", "--tags", "--no-tags"}
QUIET_GH = {"view", "list", "status", "checks", "diff", "merge"}

ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z_0-9]*=")
QUOTED_HEREDOC = re.compile(r"""<<-?[ \t]*(['"])(\w+)\1[^\n]*\n""")

SYNTAX = ("cannot inspect this shell syntax, and the command names git, rm, eval, nuke or --admin. Put zsh-only "
          "syntax such as ${(f)...} in a script file, and keep the named command on its own")
RM = ("rm -rf includes a target outside recognized temporary/build directories. It may clear a folder below /tmp or a "
      "build folder. Write a /tmp path in full: `rm -rf /tmp/my-work/old`. For any other folder, ask the user")
BRANCH = ("git branch -D would delete work that origin/main does not have, or this could not be checked. After a squash "
          "merge, run `git fetch origin main` first, then delete the branch in its own command from the repo folder. If "
          "it is still refused, keep the branch and tell the user")
GIT_RM = ("git rm deletes files from the working tree. If the task asks for this deletion, use `rm <file>` and then "
          "`git add -- <file>`")
CHECKOUT = ("git checkout paths discards working tree changes. To try the code without a change, copy the file to /tmp "
            "first and copy it back after, or read the old version with `git show <commit>:<path>`")

GH_ADMIN = ("gh pr merge --admin bypasses the required checks and the merge queue. Run `gh pr merge` without --admin after "
            "the checks pass. If the rules of the branch still refuse it, tell the user")
NUKE = ("alchemy nuke deletes every resource in the cloud account and ignores the protect policy. Keep the resources and "
        "ask the user which ones to remove")


def text(node: Node) -> str:
    return (node.text or b"").decode(errors="replace")


def find(node: Node, *kinds: str) -> list[Node]:
    """Each node of these kinds, in the order of the text."""
    found, stack = [], [node]
    while stack:
        current = stack.pop()
        if current.type in kinds:
            found.append(current)
        stack.extend(reversed(current.children))
    return found


def unwrap(words: list[str]) -> list[str]:
    """The words of the command itself, without `sudo`, `time` and the like."""
    while words and ASSIGNMENT.match(words[0]):
        words = words[1:]
    while words and posixpath.basename(words[0]) in WRAPPERS:
        wrapper, *words = words
        wrapper = posixpath.basename(wrapper)
        if wrapper == "command" and words and words[0] in {"-v", "-V"}:
            return []
        while words:
            word = words[0]
            if word == "--":
                words = words[1:]
                break
            if word.startswith("-"):
                words = words[2 if word in WRAPPERS[wrapper] else 1:]
            elif wrapper == "env" and ASSIGNMENT.match(word):
                words = words[1:]
            else:
                break
        if wrapper == "timeout":
            words = words[1:]
        if wrapper == "coproc" and "{" in words:
            words = words[words.index("{") + 1:]
    return words


def launched(words: list[str]) -> list[str]:
    """The words of the program that a package runner, `op run` or `xargs` starts."""
    while words and posixpath.basename(words[0]) in LAUNCHERS:
        values = LAUNCHERS[posixpath.basename(words[0])]
        words = words[1:]
        while words and (words[0] in values or words[0] in LAUNCH_VERBS or words[0].startswith("-")):
            words = words[2 if words[0] in values else 1:]
        words = unwrap(words)
    return words


def without_values(args: list[str], values: set[str]) -> list[str]:
    """The arguments without the value of each option in `values`."""
    return [arg for before, arg in zip(["", *args], args) if before not in values]


def subcommands(args: list[str]) -> list[str]:
    return [arg for arg in args if not arg.startswith("-")][:2]


def is_literal(word: str) -> bool:
    return bool(word) and not any(char in word for char in "$`*?[{~") and not word.startswith("-")


def is_and(node: Node) -> bool:
    return any(child.type == "&&" for child in node.children)


@dataclass
class Script:
    """One parsed command text. A value or a folder counts as known only when the text leaves no doubt."""

    source: str
    root: Node
    cwd: str
    nested: bool

    @cached_property
    def commands(self) -> list[Node]:
        return find(self.root, "command")

    @cached_property
    def runs_text(self) -> bool:
        plain = (unwrap([text(child).lstrip("\\") for child in command.children]) for command in self.commands)
        return any(words and words[0] in RUNS_TEXT for words in plain)

    @cached_property
    def variables(self) -> dict[str, tuple[str, int]]:
        """Each variable with one plain assignment that surely runs, and no other mention that could change it."""
        known: dict[str, tuple[str, int]] = {}
        if self.root.has_error or self.runs_text or "IFS" in self.source:
            return known
        for node in find(self.root, "variable_assignment"):
            match = re.fullmatch(r"(\w+)=(['\"]?)([\w./@+-]+)\2", text(node))
            if not match or not surely_runs(node):
                continue
            reads = rf"\$(?:{match[1]}\b|\{{{match[1]}\}})"
            if len(re.findall(rf"\b{match[1]}\b", re.sub(reads, "", self.source))) == 1:
                known[match[1]] = (match[3], node.end_byte)
        return known

    def value(self, node: Node) -> str:
        """The text that the shell passes on. A part that is not known stays as written, so it keeps its `$`."""
        kind = node.type
        if kind == "raw_string":
            return text(node)[1:-1]
        if kind == "ansi_c_string":
            return text(node) if "\\" in text(node) else text(node)[2:-1]
        if kind == "word":
            return re.sub(r"\\(.)", r"\1", text(node), flags=re.S)
        if kind == "string":
            raw, start, end = node.text or b"", node.start_byte, node.end_byte
            result, at = [], start + 1
            for child in node.named_children:
                # The parser leaves blanks between two parts out of every child.
                result.append(raw[at - start:child.start_byte - start].decode(errors="replace"))
                result.append(re.sub(r'\\([$`"\\])', r"\1", text(child)) if child.type == "string_content"
                              else self.value(child))
                at = child.end_byte
            result.append(raw[at - start:end - 1 - start].decode(errors="replace"))
            return "".join(result)
        if kind in {"concatenation", "command_name"}:
            return "".join(self.value(child) for child in node.children)
        if kind in {"simple_expansion", "expansion"}:
            match = re.fullmatch(r"\$(?:(\w+)|\{(\w+)\})", text(node))
            known, end = self.variables.get(match[1] or match[2], ("", -1)) if match else ("", -1)
            # In zsh, `$S:h` is the parent folder of S.
            if self.source.encode(errors="replace")[node.end_byte:node.end_byte + 1] == b":":
                return text(node)
            return known if 0 <= end <= node.start_byte else text(node)
        return text(node)

    def raw_words(self, command: Node) -> list[str]:
        skip = {"variable_assignment", "file_redirect", "herestring_redirect"}
        return [self.value(child) for child in command.children if child.type not in skip]

    def words(self, command: Node) -> list[str]:
        return unwrap(self.raw_words(command))

    def is_plain(self, command: Node) -> bool:
        """No `env -C`, `sudo`, `coproc` or the like stands before the command."""
        raw = self.raw_words(command)
        before = raw[:len(raw) - len(unwrap(raw))]
        return not any(posixpath.basename(word) in WRAPPERS.keys() - PLAIN_WRAPPERS for word in before)

    @cached_property
    def moves(self) -> list[Node]:
        return [c for c in self.commands if (self.words(c) or [""])[0] in {"cd", "pushd", "popd"}]

    def move_target(self) -> str:
        """The folder of the one `cd`. Empty when there is none, more than one, or an unclear one."""
        if self.root.has_error or self.runs_text or "CDPATH" in self.source or len(self.moves) != 1:
            return ""
        if not self.is_plain(self.moves[0]):
            return ""
        words = self.words(self.moves[0])
        return words[1] if words[0] == "cd" and len(words) == 2 and is_literal(words[1]) else ""

    def entered(self, command: Node) -> str:
        """The folder X when the command is in `cd X && ... && command`, and nothing else changes the folder."""
        target, node = self.move_target() if self.is_plain(command) else "", command
        while target and node.parent is not None and node.parent.type != "function_definition":
            parent = node.parent
            if parent.type == "list" and parent.named_children[-1] == node and is_and(parent) \
                    and self.implies_move(parent.named_children[0]):
                return target
            node = parent
        return ""

    def implies_move(self, node: Node) -> bool:
        """The node can only succeed after the one `cd` succeeded, in the same shell."""
        while node != self.moves[0]:
            if node.type == "redirected_statement":
                node = node.named_children[0]
            elif node.type == "list" and is_and(node):
                if node.named_children[-1] == self.moves[0]:
                    return True
                node = node.named_children[0]
            else:
                return False
        return True

    def repo_folders(self, command: Node) -> list[str]:
        """Each folder in which a git command can run. Empty: not known."""
        if not self.is_plain(command):
            return []
        if not self.moves:
            return [self.cwd]
        target = self.move_target()
        if not target:
            return []
        target = posixpath.join(self.cwd, target)
        # A `cd` that fails, or that runs in a subshell, leaves the shell where it was.
        return [target] if self.entered(command) else [self.cwd, target]

    @cached_property
    def branches_stay(self) -> bool:
        """No part of the command can move a branch or pick another repo after this check."""
        if self.nested or self.root.has_error or "GIT_" in self.source or ".git/" in self.source:
            return False
        if find(self.root, "function_definition") or heredoc_backticks(self.root):
            return False
        for redirect in find(self.root, "file_redirect"):
            if not re.search(r"(?:>&\d|<.*|>\s*(?:/dev/null|/tmp/[\w./-]+))$", text(redirect)) or ".." in text(redirect):
                return False
        return all(is_quiet(self.words(command)) for command in self.commands)


def heredoc_backticks(root: Node) -> list[str]:
    """The commands between backticks in here-documents that the shell expands. The parser reads them as plain text."""
    found = []
    for document in find(root, "heredoc_redirect"):
        start = find(document, "heredoc_start")
        if start and not re.search(r"['\"\\]", text(start[0])):
            for body in find(document, "heredoc_body"):
                found += re.findall(r"(?<!\\)`([^`]*)`", text(body))
    return found


def surely_runs(node: Node) -> bool:
    """The node is a statement of its own, or the first part of a list, and not in the background."""
    parent = node.parent
    if parent is not None and parent.type == "variable_assignments":
        node, parent = parent, parent.parent
    while parent is not None and parent.type == "list" and parent.named_children[0] == node:
        node, parent = parent, parent.parent
    after = node.next_sibling
    return parent is not None and parent.type == "program" and (after is None or after.type != "&")


def split_git(args: list[str]) -> tuple[list[str], bool, str, list[str]]:
    """The folders of `-C`, whether the other options before the subcommand are harmless, the subcommand, its arguments."""
    folders, plain = [], True
    while args and args[0].startswith("-"):
        flag, *args = args
        if flag in {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"} and args:
            path, *args = args
            if flag == "-C":
                folders.append(path)
            else:
                plain = False
        elif flag not in {"--no-pager", "-P"}:
            plain = False
    return folders, plain, args[0] if args else "", args[1:]


def is_quiet(words: list[str]) -> bool:
    if not words:
        return True
    name, *args = words
    if name == "gh":
        return args[:1] in (["pr"], ["run"]) and args[1:2] != [] and args[1] in QUIET_GH
    if name != "git":
        return name in QUIET
    _, plain, subcommand, args = split_git(args)
    flags = [arg for arg in args if arg.startswith("-")]
    rest = [arg for arg in args if not arg.startswith("-")]
    if not plain:
        return False
    if subcommand == "fetch":
        return all(flag in QUIET_FETCH for flag in flags) and not any(char in arg for arg in rest for char in ":+$`")
    if subcommand == "worktree":
        return rest[:1] in (["list"], ["remove"], ["prune"])
    if subcommand == "remote":
        return rest[:1] in ([], ["show"], ["prune"], ["get-url"])
    if subcommand == "push":
        return rest[:1] == ["origin"]
    if subcommand in {"checkout", "switch"}:
        return all(flag in {"-q", "--quiet", "--detach"} for flag in flags)
    if subcommand == "branch":
        return all(QUIET_BRANCH.fullmatch(flag) for flag in flags)
    return subcommand in QUIET_GIT


def safe_cleanup_target(target: str, folder: str) -> bool:
    # One list such as /tmp/work/{old,new} at the end is several targets.
    listed = re.fullmatch(r"([^{}]*)\{(\.?[\w@+-][\w.@+-]*(?:,\.?[\w@+-][\w.@+-]*)+)\}", target)
    if listed:
        return all(safe_cleanup_target(listed[1] + item, folder) for item in listed[2].split(","))
    if any(char in target for char in "$`*?[{") or target.startswith("~") or ".." in target.split("/"):
        return False
    path = posixpath.normpath(target)
    if not path.startswith("/") and path.split("/")[0] in BUILD_DIRS:
        return True
    return posixpath.normpath(posixpath.join(folder, path)).startswith(("/tmp/", "/var/tmp/"))


def short_flags(args: list[str]) -> set[str]:
    return set("".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--")))


def git(folder: str, *args: str) -> str | None:
    try:
        run = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, timeout=3)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return run.stdout.strip() if run.returncode == 0 else None


def adds_nothing(folder: str, branch: str) -> bool:
    """A merge of the branch into origin/main changes no file: true after a merge and after a squash merge."""
    base = "refs/remotes/origin/main"
    tree = git(folder, "rev-parse", "--verify", f"{base}^{{tree}}")
    merged = git(folder, "merge-tree", "--write-tree", base, f"refs/heads/{branch}")
    return tree is not None and merged == tree


def may_delete_branches(names: list[str], paths: list[str], command: Node, script: Script) -> bool:
    folders = script.repo_folders(command)
    for path in paths:
        folders = [posixpath.join(folder, path) for folder in folders] if is_literal(path) else []
    return (script.branches_stay and bool(names) and all(map(is_literal, names))
            and bool(folders) and all(folder.startswith("/") for folder in folders)
            and all(adds_nothing(folder, name) for folder in folders for name in names))


def forces_branch_delete(args: list[str]) -> bool:
    flags, short = set(args), short_flags(args)
    return "D" in short or (("d" in short or "--delete" in flags) and ("f" in short or "--force" in flags))


def check_git(args: list[str], command: Node, script: Script) -> str:
    paths, plain, subcommand, args = split_git(args)
    if any(GITHUB_HTTPS.search(arg) for arg in args):
        return "git GitHub HTTPS bypasses SSH identities and 1Password signing"
    option_args = args[:args.index("--")] if "--" in args else args
    flags, short = set(option_args), short_flags(option_args)
    dry = "--dry-run" in flags or "n" in short
    if subcommand == "reset" and flags.intersection({"--hard", "--merge"}):
        return "git reset discards working tree changes"
    if subcommand == "restore" and (("--staged" not in flags and "S" not in short) or "--worktree" in flags or "W" in short):
        return CHECKOUT.replace("checkout paths discards", "restore can discard")
    if subcommand == "checkout" and ("--" in args or "." in args):
        return CHECKOUT
    if subcommand == "clean" and ("--force" in flags or "f" in short) and not dry:
        return "git clean -f removes untracked files"
    if subcommand == "push" and ("--force" in flags or "f" in short or any(a.startswith("+") for a in args)) and not dry:
        return "git push force can overwrite remote history"
    if subcommand == "branch" and forces_branch_delete(option_args):
        names = [a for a in args if not a.startswith("-")]
        if not (plain and may_delete_branches(names, paths, command, script)):
            return BRANCH
    if subcommand == "stash" and args and args[0] in {"drop", "clear"}:
        return "git stash drop/clear deletes saved changes"
    if subcommand == "rm" and "--cached" not in flags and not dry:
        return GIT_RM
    return ""


def check_rm(args: list[str], folder: str) -> str:
    flags, targets, options = [], [], True
    for arg in args:
        if options and arg == "--":
            options = False
        elif options and arg.startswith("-"):
            flags.append(arg)
        else:
            targets.append(arg)
    short = short_flags(flags)
    recursive = "--recursive" in flags or bool(short.intersection("rR"))
    force = "--force" in flags or "f" in short
    safe = bool(targets) and all(safe_cleanup_target(target, folder) for target in targets)
    return RM if recursive and force and not safe else ""


def check_gh(args: list[str]) -> str:
    args = without_values(args, GH_VALUES)
    return GH_ADMIN if subcommands(args) == ["pr", "merge"] and any(map(GH_ADMIN_FLAG.fullmatch, args)) else ""


def check_alchemy(args: list[str]) -> str:
    names = subcommands(without_values(args, ALCHEMY_VALUES))
    return NUKE if names[:1] == ["nuke"] or names == ["unsafe", "nuke"] else ""


def check_command(command: Node, script: Script, depth: int) -> str:
    words = script.words(command)
    if not words:
        return ""
    executable, *args = words
    executable = posixpath.basename(executable)
    if executable in SHELLS:
        for index, arg in enumerate(args):
            if arg.startswith("-") and not arg.startswith("--") and "c" in arg[1:]:
                return inspect(args[index + 1], "", depth + 1) if index + 1 < len(args) else ""
    if executable == "eval":
        return inspect(" ".join(args), "", depth + 1)
    if executable == "rm":
        return check_rm(args, script.entered(command))
    if executable == "xargs":
        # The names come from another command, so a forced branch delete cannot be checked.
        at = next((i for i, arg in enumerate(args) if posixpath.basename(arg) == "git"), len(args))
        _, _, subcommand, rest = split_git(args[at + 1:])
        if subcommand == "branch" and forces_branch_delete(rest):
            return BRANCH
    program, *rest = launched(words) or [""]
    # A package runner accepts a version, as in `npx alchemy@2`.
    program = posixpath.basename(program).split("@")[0]
    if program == "gh":
        return check_gh(rest)
    if program == "alchemy":
        return check_alchemy(rest)
    return check_git(args, command, script) if executable == "git" else ""


def without_quoted_heredocs(source: str) -> str:
    """The parser misreads some long here-documents. The shell never runs the text of a quoted one, so it can go."""
    at = 0
    while match := QUOTED_HEREDOC.search(source, at):
        at = match.end()
        end = re.compile(rf"^[ \t]*{match[2]}$", re.M).search(source, at)
        start = len(source[:match.start()].encode(errors="replace"))
        tree = PARSER.parse(f"{source[:at]}{match[2]}\n".encode(errors="replace")).root_node
        # Without this check, `echo "<<'E'"` would hide the real commands of the next lines.
        real = any(start <= node.start_byte < start + len(match[0]) for node in find(tree, "heredoc_start"))
        if end and real and not tree.has_error:
            source = source[:at] + source[end.start():]
    return source


def inspect(source: str, cwd: str, depth: int) -> str:
    if depth > 8:
        return "nested shell command exceeds the guard's inspection limit"
    root = PARSER.parse(source.encode(errors="replace")).root_node
    if root.has_error:
        source = without_quoted_heredocs(source)
        root = PARSER.parse(source.encode(errors="replace")).root_node
    for command in heredoc_backticks(root):
        reason = inspect(command, "", depth + 1)
        if reason:
            return reason
    script = Script(source, root, cwd, depth > 0)
    for command in script.commands:
        reason = check_command(command, script, depth)
        if reason:
            return reason
    return SYNTAX if root.has_error and NAMES_DANGER.search(source) else ""


def check_destructive(command: str, cwd: str = "") -> tuple[bool, str]:
    reason = inspect(command, cwd, 0)
    return bool(reason), reason


def from_antigravity(data: dict) -> dict:
    """The Antigravity payload in the shape of the other harnesses."""
    call = data.get("toolCall")
    args = call.get("args") if isinstance(call, dict) else None
    if not isinstance(args, dict):
        raise ValueError("expected a tool call")
    folder, own = data.get("cwd"), args.get("Cwd")
    if isinstance(own, str):
        folder = posixpath.join(folder if isinstance(folder, str) else "", own)
    return {"tool_name": "Bash" if call.get("name") == "run_command" else "",
            "tool_input": {"command": args.get("CommandLine")}, "cwd": folder}


def extract_command(data: dict) -> str:
    name = data.get("tool_name") or data.get("tool")
    if name not in {"Bash", "bash", "shell", "exec_command"}:
        return ""
    tool_input = data.get("tool_input") or data.get("input") or {}
    if isinstance(tool_input, dict):
        command = tool_input.get("command") or tool_input.get("cmd")
        if isinstance(command, str):
            return command
    command = data.get("command") or data.get("cmd")
    return command if isinstance(command, str) else ""


def refuse(message: str) -> int:
    """Antigravity runs the command after any exit code but 0, and reads its refusal from stdout."""
    if ANTIGRAVITY in sys.argv[1:]:
        print(json.dumps({"decision": "deny", "reason": message}))
        return 0
    print(message, file=sys.stderr)
    return 2


def _timeout_handler(signum, frame):
    raise SystemExit(refuse("BLOCKED: git guard timed out inspecting the command"))


def main() -> int:
    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, _timeout_handler)
        signal.alarm(10)
    try:
        data = json.load(sys.stdin)
        if not isinstance(data, dict):
            raise ValueError("expected a hook object")
        if ANTIGRAVITY in sys.argv[1:]:
            data = from_antigravity(data)
    except (json.JSONDecodeError, ValueError):
        return refuse("Git guard received an invalid hook payload")
    command = extract_command(data)
    if command:
        cwd = data.get("cwd")
        # OpenCode sends no folder. Then a relative path and a branch cannot be checked, and they are refused.
        try:
            blocked, reason = check_destructive(command, cwd if isinstance(cwd, str) else "")
        except Exception as error:  # Any other exit code than 2 would let the command run.
            blocked = bool(NAMES_DANGER.search(command))
            reason = f"the git guard failed on this command ({type(error).__name__}). Split it into shorter commands"
        if blocked:
            return refuse(f"BLOCKED: {reason}")
    if ANTIGRAVITY in sys.argv[1:]:
        print("{}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
