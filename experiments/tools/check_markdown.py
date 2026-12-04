"""Scoped mirror of the tools/check_repo.py markdown rules for the experiments tree.

check_repo.py covers tracked and untracked files alike, but it walks the whole
repository. This script applies the same rules to experiments/ only, so edits to
this tree fail fast on the two things that break CI:
  - English default with a Simplified Chinese peer (and vice versa)
  - peer filename linked in the first 8 lines
  - no CJK in the English default (except the literal language label)
  - every local Markdown link resolves
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TREE = ROOT / "experiments"
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
HTML_LINK_RE = re.compile(r"\bhref\s*=\s*['\"]([^'\"]+)['\"]", re.IGNORECASE)

errors: list[str] = []
# Vendored sources and build output are not ours to police: idf.py downloads
# managed_components/ on first build, and git already ignores all of these.
SKIP_DIRS = {"managed_components", "build", ".git", "__pycache__"}
markdown = {p for p in TREE.rglob("*.md") if not (set(p.parts) & SKIP_DIRS)}

for path in sorted(markdown):
    rel = path.relative_to(ROOT).as_posix()
    text = path.read_text(encoding="utf-8")
    opening = "\n".join(text.splitlines()[:8])

    if path.name.endswith(".zh_CN.md"):
        default_name = f"{path.name[:-len('.zh_CN.md')]}.md"
        if path.with_name(default_name) not in markdown:
            errors.append(f"{rel}: missing English default {default_name}")
        elif default_name not in opening:
            errors.append(f"{rel}: missing top language link to {default_name}")
    else:
        chinese_name = f"{path.stem}.zh_CN.md"
        if path.with_name(chinese_name) not in markdown:
            errors.append(f"{rel}: missing Simplified Chinese peer {chinese_name}")
        elif chinese_name not in opening:
            errors.append(f"{rel}: missing top language link to {chinese_name}")
        english_prose = text.replace("简体中文", "")
        hit = CJK_RE.search(english_prose)
        if hit:
            line = english_prose.count("\n", 0, hit.start()) + 1
            errors.append(f"{rel}:{line}: default Markdown must use English prose")

    for raw in LINK_RE.findall(text) + HTML_LINK_RE.findall(text):
        target = raw.strip()
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        target = target.split("#", 1)[0].split("?", 1)[0]
        if not target:
            continue
        resolved = (ROOT / target.lstrip("/")) if target.startswith("/") else (path.parent / target)
        if not resolved.exists():
            errors.append(f"{rel}: missing link target {target}")

for line in errors:
    print(f"FAIL {line}")
print(f"checked {len(markdown)} markdown files under experiments/")
sys.exit(1 if errors else 0)
