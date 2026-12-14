"""JPlag: token-structure plagiarism matching that survives renamed variables and reordered code.

Each processed project keeps a copy of its source files under data/corpus/<window>/all/s<id>. A new project
is compared against all the others in the same window. JPlag only parses the files; nothing is executed.
"""
import csv
import shutil
import subprocess
from collections import Counter
from pathlib import Path

from .. import config

TOOLS = Path(__file__).resolve().parents[2] / "tools"
JAR = TOOLS / "jplag" / "jplag.jar"
LANGUAGES = {"python": "python3", "java": "java", "cpp": "cpp", "c": "c", "csharp": "csharp",
             "javascript": "javascript", "typescript": "typescript", "kotlin": "kotlin", "go": "golang",
             "rust": "rust", "swift": "swift"}
SUFFIXES = {"python": ".py", "java": ".java", "cpp": ".cpp,.hpp,.cc,.h", "c": ".c,.h", "csharp": ".cs",
            "javascript": ".js,.jsx", "typescript": ".ts,.tsx", "kotlin": ".kt", "go": ".go", "rust": ".rs",
            "swift": ".swift"}


def version() -> str | None:
    if not JAR.is_file() or not shutil.which("java"):
        return None
    note = JAR.with_name("VERSION")
    return note.read_text().strip() if note.is_file() else "installed"


def _write(folder: Path, sources) -> None:
    shutil.rmtree(folder, ignore_errors=True)
    for src in sources:
        if src.lang not in LANGUAGES or src.path.endswith(".ipynb"):
            continue
        target = folder / src.path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(src.text, encoding="utf-8")


def run(ctx, team_of: dict[int, dict]) -> dict:
    """Compare this project with the others in its window. Returns {} when JPlag cannot run."""
    if not version():
        return {}
    sub = ctx.sub
    base = config.DATA_DIR / "corpus" / str(sub.window_id)
    everyone, mine_root = base / "all", base / f"new_{sub.id}"
    mine = mine_root / f"s{sub.id}"
    shutil.rmtree(everyone / f"s{sub.id}", ignore_errors=True)  # a re-run replaces the earlier copy
    shutil.rmtree(mine_root, ignore_errors=True)
    _write(mine, ctx.sources)
    lines = Counter()
    for src in ctx.sources:
        if src.lang in LANGUAGES and not src.path.endswith(".ipynb"):
            lines[src.lang] += len(src.lines)
    result: dict = {}
    try:
        if not lines:
            return {"ran": False, "note": "No code in a language JPlag reads."}
        lang = lines.most_common(1)[0][0]
        others = [p for p in everyone.glob("s*") if p.is_dir()] if everyone.is_dir() else []
        if not others:
            return {"ran": False, "language": lang, "note": "No other projects to compare with yet."}
        out = base / f"out_{sub.id}"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        command = ["java", "-Xmx1g", "-jar", str(JAR), "-l", LANGUAGES[lang], "-M", "RUN", "--csv-export",
                   "-new", str(mine_root), "-old", str(everyone), "-r", str(out / "res"), "--overwrite",
                   "--cluster-skip", "--log-level", "ERROR", "-p", SUFFIXES[lang]]
        try:
            subprocess.run(command, capture_output=True, timeout=900, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return {"ran": False, "language": lang, "note": "JPlag did not finish in time."}
        table = out / "res" / "results.csv"
        matches = []
        if table.is_file():
            with table.open(encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    names = [row["submissionName1"].replace("\\", "/"), row["submissionName2"].replace("\\", "/")]
                    other = next((n for n in names if not n.endswith(f"/s{sub.id}")), None)
                    if other is None or len({*names}) < 2:
                        continue
                    other_id = int(other.rsplit("/s", 1)[-1]) if other.rsplit("/s", 1)[-1].isdigit() else None
                    pct = round(100 * float(row["maxSimilarity"]), 1)
                    if other_id in team_of and pct >= 5:
                        matches.append({"submission_id": other_id, **team_of[other_id], "pct": pct})
        shutil.rmtree(out, ignore_errors=True)
        matches.sort(key=lambda m: -m["pct"])
        result = {"ran": True, "language": lang, "version": version(), "compared_with": len(others),
                  "pct": matches[0]["pct"] if matches else 0.0, "matches": matches[:5]}
        return result
    finally:
        everyone.mkdir(parents=True, exist_ok=True)
        if mine.is_dir():
            shutil.move(str(mine), str(everyone / f"s{sub.id}"))
        shutil.rmtree(mine_root, ignore_errors=True)


def main_language(sources) -> str | None:
    lines = Counter()
    for src in sources:
        if src.lang in LANGUAGES and not src.path.endswith(".ipynb"):
            lines[src.lang] += len(src.lines)
    return lines.most_common(1)[0][0] if lines else None


def store(ctx) -> dict:
    """Keep this project's source for the whole-batch comparison, without comparing now."""
    if not version():
        return {}
    sub = ctx.sub
    _write(config.DATA_DIR / "corpus" / str(sub.window_id) / "all" / f"s{sub.id}", ctx.sources)
    lang = main_language(ctx.sources)
    if not lang:
        return {"ran": False, "note": "No code in a language JPlag reads."}
    return {"ran": False, "language": lang, "note": "Compared with all projects when the whole batch has been reviewed."}


def run_window(window_id: int, language_of: dict[int, str]) -> dict[int, list[tuple[int, float]]]:
    """One JPlag run per language over every stored project of the assessment.
    Returns, for each project, the other projects it resembles: [(other_id, percent), ...]."""
    everyone = config.DATA_DIR / "corpus" / str(window_id) / "all"
    found: dict[int, list[tuple[int, float]]] = {}
    if not version() or not everyone.is_dir():
        return found
    for lang, count in Counter(language_of.values()).items():
        if count < 2 or lang not in LANGUAGES:
            continue
        out = everyone.parent / f"batch_{lang}"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        command = ["java", "-Xmx4g", "-jar", str(JAR), "-l", LANGUAGES[lang], "-M", "RUN", "--csv-export",
                   "-r", str(out / "res"), "--overwrite", "--cluster-skip", "--log-level", "ERROR",
                   "-p", SUFFIXES[lang], "-n", "30000", str(everyone)]
        try:
            subprocess.run(command, capture_output=True, timeout=6 * 3600, check=False)
        except (OSError, subprocess.TimeoutExpired):
            shutil.rmtree(out, ignore_errors=True)
            continue
        table = out / "res" / "results.csv"
        if table.is_file():
            with table.open(encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    ids = []
                    for name in (row["submissionName1"], row["submissionName2"]):
                        tail = name.replace("\\", "/").rsplit("/", 1)[-1]
                        ids.append(int(tail[1:]) if tail[:1] == "s" and tail[1:].isdigit() else None)
                    pct = round(100 * float(row["maxSimilarity"]), 1)
                    first, second = ids
                    if first is None or second is None or first == second or pct < 5:
                        continue
                    if language_of.get(first) == lang and language_of.get(second) == lang:
                        found.setdefault(first, []).append((second, pct))
                        found.setdefault(second, []).append((first, pct))
        shutil.rmtree(out, ignore_errors=True)
    return found
