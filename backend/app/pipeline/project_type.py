"""Identify the project type from the files that are actually in the repository."""
import re

from .files import read_text, walk

DEP_FILES = (
    "requirements.txt", "requirements-dev.txt", "pyproject.toml", "environment.yml", "setup.py", "Pipfile",
    "package.json", "pom.xml", "build.gradle", "build.gradle.kts", "pubspec.yaml",
)
MODEL_EXT = (".pt", ".pth", ".h5", ".onnx", ".keras", ".tflite", ".safetensors")
IMPORT_RE = re.compile(r"^\s*(?:import|from)\s+([A-Za-z_][\w]*)", re.M)


def _has(text: str, *words: str) -> str | None:
    for word in words:
        if re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text):
            return word
    return None


def run(ctx) -> tuple[str, dict]:
    root = ctx.root
    names, ext_count = [], {}
    for file in walk(root):
        rel = file.relative_to(root).as_posix()
        names.append(rel)
        ext_count[file.suffix.lower()] = ext_count.get(file.suffix.lower(), 0) + 1
    deps = "\n".join(read_text(root, rel, 60_000) for rel in names if rel.rsplit("/", 1)[-1] in DEP_FILES).lower()
    imports = {m.lower() for src in ctx.sources if src.lang == "python" for m in IMPORT_RE.findall(src.text)}
    blob = deps + "\n" + "\n".join(sorted(imports))
    evidence: list[str] = []

    primary, family = None, "software"
    hdl = ext_count.get(".v", 0) + ext_count.get(".sv", 0) + ext_count.get(".vhd", 0)
    if hdl >= 2:
        primary = "VLSI design"
        evidence.append(f"{hdl} HDL files")
    elif ext_count.get(".ino") or any(n.endswith("platformio.ini") for n in names):
        primary = "IoT and embedded"
        evidence.append("Arduino or PlatformIO files")
    else:
        framework = _has(blob, "torch", "tensorflow", "keras", "jax", "transformers")
        models = [n for n in names if n.lower().endswith(MODEL_EXT)]
        classic = _has(blob, "sklearn", "scikit-learn", "xgboost", "lightgbm", "catboost")
        llm = _has(blob, "openai", "anthropic", "google-genai", "google-generativeai", "langchain", "llama_index",
                   "llama-index")
        if framework or models:
            label = {"torch": "PyTorch", "tensorflow": "TensorFlow", "keras": "Keras", "jax": "JAX",
                     "transformers": "Transformers"}.get(framework or "", "saved model")
            primary, family = f"Deep learning ({label})", "ml"
            evidence.append(f"uses {framework}" if framework else f"model file {models[0]}")
        elif classic:
            primary, family = "Machine learning", "ml"
            evidence.append(f"uses {classic}")
        elif llm:
            primary = "AI application (LLM)"
            evidence.append(f"uses {llm}")

    web = _has(blob, "react", "next", "vue", "@angular/core", "express", "django", "flask", "fastapi",
               "spring-boot-starter-web", "streamlit")
    mobile = any(n.endswith("pubspec.yaml") or n.endswith("AndroidManifest.xml") for n in names)
    if primary is None:
        if mobile:
            primary = "Software engineering (mobile)"
            evidence.append("mobile app files")
        elif web:
            primary = "Software engineering (web)"
            evidence.append(f"uses {web}")
        else:
            primary = "Software engineering"
            evidence.append("no ML, hardware or web framework found")
    elif web and family == "ml":
        primary += " with a web app"
        evidence.append(f"uses {web}")
    if ext_count.get(".ipynb"):
        evidence.append(f"{ext_count['.ipynb']} notebooks")

    ctx.sub.project_type = primary
    ctx.facts["type"] = {"label": primary, "family": family, "evidence": evidence}
    return f"{primary} · {', '.join(evidence)}", ctx.facts["type"]
