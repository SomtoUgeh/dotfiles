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
from dataclasses import dataclass, field

import tree_sitter_bash
from tree_sitter import Language, Node, Parser

PARSER = Parser(Language(tree_sitter_bash.language()))

BUILD_DIRS = {"node_modules", ".next", "dist", "build", "__pycache__",
              ".pytest_cache", ".mypy_cache", "target", ".gradle", ".cache"}
GIT_VALUE_FLAGS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}
GITHUB_HTTPS = re.compile(r"^https://(?:github\.com|gist\.github\.com)(?:[/:?]|$)", re.I)
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
WRAPPERS = {"command", "builtin", "exec", "env", "sudo", "noglob", "time", "nohup", "timeout"}
# Builtins that can set a variable in a way that this file does not follow.
SETS_VARIABLES = {"read", "unset", "mapfile", "readarray", "printf", "getopts", "let", "source", ".", "eval"}

QUOTED_HEREDOC = re.compile(r"""(<<-?[ \t]*(['"])(\w+)\2[^\n]*\n).*?(^[ \t]*\3$)""", re.S | re.M)

# The branch is checked before the command runs, so a command that also moves a branch or picks another repo is not certain.
MOVES_BRANCHES = re.compile(
    r"\bgit\b[^\n;&|]*\s(?:commit|merge|cherry-pick|rebase|am|pull|revert|reset|update-ref|symbolic-ref)(?![\w-])"
    r"|\bgit\b[^\n;&|]*\sfetch\b[^\n;&|]*:|\bGIT_(?:DIR|COMMON_DIR|WORK_TREE|NAMESPACE)\b")

SYNTAX = ("cannot inspect this shell syntax, and the command names git, rm or eval. Put zsh-only syntax such as "
          "${(f)...} in a script file, and keep the git or rm command on its own")
RM = ("rm -rf includes a target outside recognized temporary/build directories. It may clear a folder below /tmp or a "
      "build folder. Write a /tmp path in full: `rm -rf /tmp/my-work/old`. For any other folder, ask the user")
BRANCH = ("git branch -D would delete work that origin/main does not have, or this could not be checked. After a squash "
          "merge, run `git fetch origin main` first, then delete the branch in its own command from the repo folder. If "
          "it is still refused, keep the branch and tell the user")
GIT_RM = ("git rm deletes files from the working tree. If the task asks for this deletion, use `rm <file>` and then "
          "`git add -- <file>`")
CHECKOUT = ("git checkout paths discards working tree changes. To try the code without a change, copy the file to /tmp "
            "first and copy it back after, or read the old version with `git show <commit>:<path>`")


@dataclass
class State:
    """What is certain at this point of the command: the possible folders and the variables with a literal value."""

    folders: set[str] = field(default_factory=set)
    variables: dict[str, str] = field(default_factory=dict)
    branches_stay: bool = True

    def copy(self) -> "State":
        return State(set(self.folders), dict(self.variables), self.branches_stay)


def text(node: Node) -> str:
    return (node.text or b"").decode(errors="replace")


def value(node: Node, state: State) -> str:
    """The text that the shell passes on. A part that is not certain stays as written, so it keeps its `$`."""
    kind = node.type
    if kind == "raw_string":
        return text(node)[1:-1]
    if kind == "ansi_c_string":
        return text(node)[2:-1]
    if kind == "word":
        return re.sub(r"\\(.)", r"\1", text(node), flags=re.S)
    if kind == "string":
        raw, start, end = node.text or b"", node.start_byte, node.end_byte
        result, at = [], start + 1
        for child in node.named_children:
            # The parser leaves blanks between two parts out of every child.
            result.append(raw[at - start:child.start_byte - start].decode(errors="replace"))
            result.append(re.sub(r'\\([$`"\\])', r"\1", text(child)) if child.type == "string_content" else value(child, state))
            at = child.end_byte
        result.append(raw[at - start:end - 1 - start].decode(errors="replace"))
        return "".join(result)
    if kind in {"concatenation", "command_name"}:
        return "".join(value(child, state) for child in node.children)
    if kind in {"simple_expansion", "expansion"}:
        match = re.fullmatch(r"\$(?:(\w+)|\{(\w+)\})", text(node))
        known = state.variables.get(match[1] or match[2]) if match else None
        return known if known is not None else text(node)
    return text(node)


def unwrap(words: list[str]) -> list[str]:
    while words and re.match(r"^[A-Za-z_][A-Za-z_0-9]*=", words[0]):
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
                takes_value = word in {"-u", "--user", "-g", "--group", "-C", "--chdir", "--unset", "-k", "-s"}
                words = words[2 if takes_value else 1:]
            elif wrapper == "env" and re.match(r"^[A-Za-z_][A-Za-z_0-9]*=", word):
                words = words[1:]
            else:
                break
        if wrapper == "timeout":
            words = words[1:]
    return words


def safe_cleanup_target(target: str, folders: set[str]) -> bool:
    if any(char in target for char in "$`*?[{~") or ".." in target.split("/"):
        return False
    path = posixpath.normpath(target)
    if not path.startswith("/") and path.split("/")[0] in BUILD_DIRS:
        return True
    paths = [path] if path.startswith("/") else [posixpath.normpath(posixpath.join(f, path)) for f in folders]
    return bool(paths) and all(p.startswith(("/tmp/", "/var/tmp/")) for p in paths)


def short_flags(args: list[str]) -> set[str]:
    return set("".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--")))


def git(folder: str, *args: str) -> str | None:
    try:
        run = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return run.stdout.strip() if run.returncode == 0 else None


def adds_nothing(folder: str, branch: str) -> bool:
    """A merge of the branch into origin/main changes no file: true after a merge and after a squash merge."""
    base = "refs/remotes/origin/main"
    tree = git(folder, "rev-parse", "--verify", f"{base}^{{tree}}")
    merged = git(folder, "merge-tree", "--write-tree", base, f"refs/heads/{branch}")
    return tree is not None and merged == tree


def merged_branches(names: list[str], folders: set[str]) -> bool:
    known = [f for f in folders if git(f, "rev-parse", "--git-dir") is not None]
    if not names or not known or any(char in name for name in names for char in "$`*?[{"):
        return False
    return all(adds_nothing(folder, name) for folder in known for name in names)


def check_git(args: list[str], state: State) -> str:
    folders, certain = state.folders, state.branches_stay
    while args and args[0].startswith("-"):
        flag, *args = args
        if flag.startswith(("--git-dir=", "--work-tree=", "--namespace=")):
            certain = False
        if flag in GIT_VALUE_FLAGS and args:
            path, *args = args
            if flag == "-C":
                folders = {posixpath.join(f, path) for f in folders} if folders else {path}
            elif flag != "-c":
                certain = False
    if not args:
        return ""
    subcommand, *args = args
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
    if subcommand == "branch" and ("D" in short or (("d" in short or "--delete" in flags) and ("f" in short or "--force" in flags))):
        names = [a for a in args if not a.startswith("-")]
        if not (certain and merged_branches(names, folders)):
            return BRANCH
    if subcommand == "stash" and args and args[0] in {"drop", "clear"}:
        return "git stash drop/clear deletes saved changes"
    if subcommand == "rm" and "--cached" not in flags and not dry:
        return GIT_RM
    return ""


def check_words(words: list[str], state: State, depth: int) -> str:
    words = unwrap(words)
    if not words:
        return ""
    executable, *args = words
    executable = posixpath.basename(executable)
    if executable in SHELLS:
        for index, arg in enumerate(args):
            if arg.startswith("-") and not arg.startswith("--") and "c" in arg[1:]:
                return inspect(args[index + 1], state.copy(), depth + 1) if index + 1 < len(args) else ""
    if executable == "eval":
        return inspect(" ".join(args), state.copy(), depth + 1)
    if executable == "rm":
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
        if recursive and force and (not targets or not all(safe_cleanup_target(t, state.folders) for t in targets)):
            return RM
    if executable == "xargs" and "git" in args:
        # The names come from another command, so a forced branch delete cannot be checked.
        reason = check_git(args[args.index("git") + 1:], State(branches_stay=False))
        return reason if reason == BRANCH else ""
    return check_git(args, state) if executable == "git" else ""


def assigned(node: Node) -> set[str]:
    """Each variable that a part of the command can set. "*" stands for all of them."""
    names: set[str] = set()
    stack = [node]
    while stack:
        current = stack.pop()
        stack.extend(current.children)
        if current.type in {"variable_assignment", "for_statement", "c_style_for_statement", "select_statement"}:
            names.update(text(c).split("[")[0] for c in current.children if c.type in {"variable_name", "subscript"})
        elif current.type in {"declaration_command", "unset_command", "function_definition", "arithmetic_expansion"}:
            names.add("*")
        elif current.type == "command_name" and text(current) in SETS_VARIABLES:
            names.add("*")
    return names


def forget(state: State, names: set[str]) -> None:
    for name in list(state.variables):
        if name in names or "*" in names:
            del state.variables[name]


def walk(node: Node, state: State, depth: int) -> str:
    """The first reason to refuse. Changes `state` to what is certain after the node."""
    kind = node.type
    if kind == "variable_assignment":
        reason = walk_all(node.named_children, state, depth)
        name, given = node.child_by_field_name("name"), node.child_by_field_name("value")
        forget(state, assigned(node))
        if name is not None and given is not None and name.type == "variable_name" and "+=" not in text(node).split(text(given))[0]:
            result = value(given, state)
            # An unquoted value with a blank or a pattern becomes several words later.
            if re.fullmatch(r"[\w./@:+-]+", result):
                state.variables[text(name)] = result
        return reason
    if kind == "command":
        reason = walk_all(node.named_children, state.copy(), depth)
        words = [value(c, state) for c in node.children if c.type not in {"variable_assignment", "file_redirect", "herestring_redirect"}]
        reason = reason or check_words(words, state, depth)
        plain = unwrap(words)
        if plain and plain[0] in {"cd", "pushd", "popd"}:
            target = next((w for w in plain[1:] if not w.startswith("-")), "")
            certain = plain[0] == "cd" and target and not any(c in target for c in "$`*?[{~")
            # A `cd` that fails leaves the shell where it was, so both folders stay possible.
            state.folders = state.folders | {posixpath.join(f, target) for f in state.folders} if certain else set()
        forget(state, assigned(node) - {text(c.children[0]) for c in node.children if c.type == "variable_assignment"})
        return reason
    if kind == "list":
        left, right = node.named_children[0], node.named_children[-1]
        before = state.copy()
        reason = walk(left, state, depth)
        after_left = state.copy()
        if any(c.type == "&&" for c in node.children):
            entered = {f for f in state.folders if f not in before.folders}
            branch = State(entered or state.folders, dict(state.variables), state.branches_stay)
        else:
            branch = State(before.folders | state.folders, dict(state.variables), state.branches_stay)
            forget(branch, assigned(left))
        reason = reason or walk(right, branch, depth)
        # The right side may not have run. In `a && b && c` this list is itself the left side, which did run.
        joined = node.parent is not None and node.parent.type == "list" and node.parent.named_children[0] == node
        if joined and any(c.type == "&&" for c in node.parent.children) and any(c.type == "&&" for c in node.children):
            state.folders, state.variables = branch.folders, branch.variables
        else:
            state.folders = after_left.folders | branch.folders if branch.folders and after_left.folders else set()
            forget(state, assigned(node))
        return reason
    if kind in {"program", "redirected_statement", "heredoc_redirect", "heredoc_body"}:
        return walk_all(node.named_children, state, depth)
    if kind in {"subshell", "command_substitution", "process_substitution", "pipeline"}:
        return walk_all(node.named_children, state.copy(), depth)
    # A loop, a condition, a group or a function: its parts run zero or more times, in an order that is not followed.
    names = assigned(node)
    forget(state, names)
    changes = any(text(n) in {"cd", "pushd", "popd"} for n in find(node, "command_name"))
    inner = State(set() if changes else set(state.folders), dict(state.variables), state.branches_stay)
    reason = ""
    for child in node.named_children:
        reason = reason or walk(child, inner.copy(), depth)
    if changes:
        state.folders = set()
    return reason


def walk_all(nodes: list[Node], state: State, depth: int) -> str:
    for node in nodes:
        reason = walk(node, state, depth)
        if reason:
            return reason
    return ""


def find(node: Node, kind: str) -> list[Node]:
    found, stack = [], [node]
    while stack:
        current = stack.pop()
        if current.type == kind:
            found.append(current)
        stack.extend(current.children)
    return found


def inspect(command: str, state: State, depth: int) -> str:
    if depth > 8:
        return "nested shell command exceeds the guard's inspection limit"
    root = PARSER.parse(command.encode()).root_node
    if root.has_error:
        # The parser misreads some long here-documents. The shell never runs the text of a quoted one.
        shorter = PARSER.parse(QUOTED_HEREDOC.sub(r"\1\4", command).encode()).root_node
        root = root if shorter.has_error else shorter
    reason = walk(root, state, depth)
    if not reason and root.has_error and re.search(r"\b(?:git|rm|eval)\b", command):
        return SYNTAX
    return reason


def check_destructive(command: str, cwd: str = "") -> tuple[bool, str]:
    reason = inspect(command, State({cwd} if cwd else set(), branches_stay=not MOVES_BRANCHES.search(command)), 0)
    return bool(reason), reason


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


def _timeout_handler(signum, frame):
    print("BLOCKED: git guard timed out inspecting the command", file=sys.stderr)
    raise SystemExit(2)


def main() -> int:
    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, _timeout_handler)
        signal.alarm(10)
    try:
        data = json.load(sys.stdin)
        if not isinstance(data, dict):
            raise ValueError("expected a hook object")
    except (json.JSONDecodeError, ValueError):
        print("Git guard received an invalid hook payload", file=sys.stderr)
        return 2
    command = extract_command(data)
    if command:
        cwd = data.get("cwd")
        # OpenCode sends no folder. Then a relative path and a branch cannot be checked, and they are refused.
        blocked, reason = check_destructive(command, cwd if isinstance(cwd, str) else "")
        if blocked:
            print(f"BLOCKED: {reason}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
