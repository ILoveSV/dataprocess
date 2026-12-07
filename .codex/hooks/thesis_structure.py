"""Codex lifecycle hook for the thesis source layout."""
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "thesis" / "论文终稿"
BUILD = SOURCE / "build"
MANIFEST = Path(__file__).with_name("thesis-layout.txt")

PATCH_HEADER = re.compile(r"^\*\*\* (Add File|Delete File|Update File|Move to): (.+)$", re.M)
SHELL_MUTATION = re.compile(
    r"(?:^|[;\n|{(&])\s*(?:(?:sudo|command)\s+)?"
    r"(?P<verb>git(?:\.exe)?\s+(?:mv|rm|clean)|"
    r"remove-item|rename-item|move-item|new-item|mkdir|md|rmdir|rd|"
    r"del|erase|ren|move|mv|rm|ri|rni|mi|ni|touch|mklink|"
    r"copy-item|copy|cp|set-content|add-content|out-file)"
    r"(?=\s|$)",
    re.I,
)
ARGUMENT = re.compile(r"""["']([^"'|\r\n]+)["']|([^\s;|(){}="'&]+)""")
LOCAL_PATH_NAMES = {SOURCE.name.casefold(), "thesis", "build", "chapters", "figs", "figures", ".", ".."}


def path_under(path, parent):
    return path == parent or parent in path.parents


def scoped(path):
    return path_under(path, SOURCE) or (path_under(SOURCE, path) and path_under(path, ROOT))


def protected(path):
    return scoped(path) and not path_under(path, BUILD)


def absolute_path(raw, cwd):
    return Path(os.path.abspath(cwd / raw.strip().replace("\\", "/")))


def patch_changes_layout(command, cwd):
    old_path = None
    for operation, raw in PATCH_HEADER.findall(command):
        target = absolute_path(raw, cwd)
        if operation == "Update File":
            old_path = target
        elif operation == "Move to":
            if protected(target) or (old_path is not None and protected(old_path)):
                return True
        elif protected(target):
            return True
    return False


def shell_changes_layout(command, cwd):
    matches = list(SHELL_MUTATION.finditer(command))
    if not matches:
        return False

    def candidates(text):
        for quoted, bare in ARGUMENT.findall(text):
            value = quoted or bare
            if value.startswith(("-", "$")):
                continue
            if "/" in value or "\\" in value or "." in value or value.casefold() in LOCAL_PATH_NAMES:
                yield absolute_path(value, cwd)

    # Resolve direct arguments first. For computed arguments, also consider path
    # literals elsewhere in the same command (for example a PowerShell assignment).
    for match in matches:
        tail = re.split(r"[;\n|}]", command[match.end():], maxsplit=1)[0]
        targets = list(candidates(tail))
        verb = match.group("verb").casefold()
        if verb in {"copy-item", "copy", "cp"} and len(targets) >= 2:
            source, destination = targets[0], targets[1]
            if destination.is_dir():
                destination /= source.name
            if protected(destination) and not destination.is_file():
                return True
            continue
        if verb in {"set-content", "add-content", "out-file"} and targets:
            if protected(targets[0]) and not targets[0].is_file():
                return True
            continue
        if any(protected(path) for path in targets):
            return True
        if not targets and (
            path_under(cwd, SOURCE) and not path_under(cwd, BUILD)
            or any(protected(path) for path in candidates(command))
        ):
            return True
    return False


def layout_changes():
    expected = set(MANIFEST.read_text(encoding="utf-8").splitlines())
    actual = set()
    if SOURCE.is_dir() and not SOURCE.is_symlink():
        actual.add(SOURCE.relative_to(ROOT).as_posix() + "/")
        for directory, dirs, files in os.walk(SOURCE):
            parent = Path(directory)
            for name in dirs[:]:
                path = parent / name
                if path == BUILD:
                    dirs.remove(name)
                elif path.is_symlink() or getattr(path, "is_junction", lambda: False)():
                    dirs.remove(name)
                    actual.add(path.relative_to(ROOT).as_posix() + " [link]")
                else:
                    actual.add(path.relative_to(ROOT).as_posix() + "/")
            for name in files:
                path = parent / name
                suffix = " [link]" if path.is_symlink() else ""
                actual.add(path.relative_to(ROOT).as_posix() + suffix)
    return sorted(expected - actual), sorted(actual - expected)


def emit(value):
    # ASCII JSON avoids changing the payload encoding in Windows PowerShell.
    print(json.dumps(value, ensure_ascii=True))


def main():
    event = json.load(sys.stdin)
    phase = event.get("hook_event_name")
    if phase == "PreToolUse":
        tool = event.get("tool_name")
        tool_input = event.get("tool_input") or {}
        command = tool_input.get("command") or ""
        cwd = Path(tool_input.get("workdir") or event.get("cwd") or ROOT)
        if (
            tool == "apply_patch" and patch_changes_layout(command, cwd)
            or tool == "Bash" and shell_changes_layout(command, cwd)
        ):
            emit({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": (
                    "论文源文件和目录使用固定路径。请在原文件中修改内容，"
                    "编译产物写入论文目录的 build/。"
                ),
            }})
    elif phase == "PostToolUse":
        missing, extra = layout_changes()
        if missing or extra:
            details = "；".join(
                label + "、".join(paths[:8])
                for label, paths in (("缺少：", missing), ("新增：", extra))
                if paths
            )
            emit({
                "decision": "block",
                "reason": "论文源目录的实际结构与路径清单不一致。先核查本次操作。"
                "如有用户原有改动或无法安全恢复，请报告具体路径。" + details,
            })


if __name__ == "__main__":
    main()
