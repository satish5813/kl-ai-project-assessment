"""Reads the snapshot's source files. Student code is only ever read as text, never run."""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {
    ".git", "node_modules", "venv", ".venv", "env", "dist", "build", "__pycache__", "vendor", "target",
    ".next", ".idea", ".vscode", "site-packages", "bower_components", ".gradle", "Pods", "out", "coverage",
}
CODE_EXT = {
    ".py": "python", ".ipynb": "python", ".js": "javascript", ".jsx": "javascript", ".ts": "typescript",
    ".tsx": "typescript", ".java": "java", ".kt": "kotlin", ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp",
    ".cs": "csharp", ".go": "go", ".rb": "ruby", ".php": "php", ".swift": "swift", ".rs": "rust",
    ".dart": "dart", ".v": "verilog", ".sv": "verilog", ".vhd": "vhdl", ".ino": "arduino", ".m": "matlab",
    ".html": "html", ".css": "css", ".sql": "sql",
}
MARKUP = {"html", "css", "sql"}
NO_CODE = ("has no code files yet, so it cannot be reviewed. A project that is still being built is not processed. "
           "Add the project's code (for example .py, .java, .js, .php, .cs or .html files)")


def has_code(paths) -> bool:
    """True when at least one path is a program file the review reads. README, data and images do not count."""
    return any(Path(p).suffix.lower() in CODE_EXT for p in paths)
MAX_FILE_BYTES = 400_000
MAX_FILES = 4000


@dataclass
class SourceFile:
    path: str
    lang: str
    text: str
    lines: list[str] = field(default_factory=list)

    @property
    def is_test(self) -> bool:
        lower = self.path.lower()
        name = lower.rsplit("/", 1)[-1]
        return (
            name.startswith("test_") or "_test." in name or ".test." in name or ".spec." in name
            or "/tests/" in f"/{lower}" or "/test/" in f"/{lower}" or "/__tests__/" in f"/{lower}"
            # .NET: test projects are folders named like App.Tests, test classes files named like UserTests.cs
            or any(part.endswith((".tests", ".test", ".unittests", ".integrationtests")) for part in lower.split("/")[:-1])
            or (self.lang == "csharp" and re.search(r"Tests?\.cs$", self.path.rsplit("/", 1)[-1]) is not None)
        )


def _notebook_code(raw: str) -> str:
    try:
        cells = json.loads(raw).get("cells", [])
    except (ValueError, AttributeError):
        return ""
    parts = []
    for cell in cells:
        if cell.get("cell_type") == "code":
            source = cell.get("source", "")
            parts.append("".join(source) if isinstance(source, list) else str(source))
    return "\n\n".join(parts)


def walk(root: Path):
    """Yield every regular file under root, skipping dependency and build folders."""
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir())
        except OSError:
            continue
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                if entry.name not in SKIP_DIRS:
                    stack.append(entry)
            elif entry.is_file():
                yield entry


def load_sources(root: Path) -> list[SourceFile]:
    sources: list[SourceFile] = []
    for file in walk(root):
        lang = CODE_EXT.get(file.suffix.lower())
        if not lang or file.name.endswith((".min.js", ".min.css")):
            continue
        try:
            if file.stat().st_size > MAX_FILE_BYTES and file.suffix.lower() != ".ipynb":
                continue
            raw = file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        text = _notebook_code(raw) if file.suffix.lower() == ".ipynb" else raw
        if not text.strip():
            continue
        sources.append(SourceFile(file.relative_to(root).as_posix(), lang, text, text.splitlines()))
        if len(sources) >= MAX_FILES:
            break
    return sources


def read_text(root: Path, rel: str, limit: int = 200_000) -> str:
    target = (root / rel).resolve()
    if root.resolve() not in target.parents or not target.is_file():
        return ""
    try:
        return target.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def find_readme(root: Path) -> str:
    for name in ("README.md", "readme.md", "Readme.md", "README.rst", "README.txt", "README"):
        text = read_text(root, name)
        if text:
            return text
    return ""
