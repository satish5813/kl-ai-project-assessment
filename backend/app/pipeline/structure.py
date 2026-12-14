"""Maps the project: folder structure, programming languages, frameworks and tools, and infrastructure.

Everything is read from file names, dependency files and import lines. Nothing is executed.
"""
import json
import re
from collections import defaultdict

from .files import read_text, walk

LANG_LABEL = {
    "python": "Python", "javascript": "JavaScript", "typescript": "TypeScript", "java": "Java", "kotlin": "Kotlin",
    "c": "C", "cpp": "C++", "csharp": "C#", "go": "Go", "ruby": "Ruby", "php": "PHP", "swift": "Swift",
    "rust": "Rust", "dart": "Dart", "verilog": "Verilog", "vhdl": "VHDL", "arduino": "Arduino", "matlab": "MATLAB",
    "html": "HTML", "css": "CSS", "sql": "SQL",
}
LAYERS = [
    ("frontend", "User interface"), ("backend", "Application and server"), ("ml", "Data and machine learning"),
    ("database", "Data storage"), ("external", "External services"), ("testing", "Testing"),
    ("infra", "Infrastructure and deployment"),
]
KNOWN = {
    "frontend": {
        "react": "React", "vue": "Vue", "@angular/core": "Angular", "svelte": "Svelte", "next": "Next.js",
        "nuxt": "Nuxt", "tailwindcss": "Tailwind CSS", "bootstrap": "Bootstrap", "jquery": "jQuery", "vite": "Vite",
        "redux": "Redux", "streamlit": "Streamlit", "gradio": "Gradio", "tkinter": "Tkinter", "flutter": "Flutter",
        "react-native": "React Native", "expo": "Expo", "pyqt5": "PyQt", "kivy": "Kivy",
    },
    "backend": {
        "fastapi": "FastAPI", "flask": "Flask", "django": "Django", "express": "Express", "@nestjs/core": "NestJS",
        "spring-boot": "Spring Boot", "koa": "Koa", "uvicorn": "Uvicorn", "gunicorn": "Gunicorn",
        "laravel": "Laravel", "socket.io": "Socket.IO", "celery": "Celery", "gin-gonic": "Gin", "rails": "Rails",
    },
    "ml": {
        "numpy": "NumPy", "pandas": "pandas", "sklearn": "scikit-learn", "scikit-learn": "scikit-learn",
        "tensorflow": "TensorFlow", "torch": "PyTorch", "keras": "Keras", "xgboost": "XGBoost",
        "lightgbm": "LightGBM", "cv2": "OpenCV", "opencv-python": "OpenCV", "transformers": "Transformers",
        "matplotlib": "Matplotlib", "seaborn": "Seaborn", "nltk": "NLTK", "spacy": "spaCy",
        "langchain": "LangChain", "openai": "OpenAI API", "google-generativeai": "Gemini API", "scipy": "SciPy",
    },
    "database": {
        "sqlalchemy": "SQLAlchemy", "psycopg2": "PostgreSQL", "psycopg2-binary": "PostgreSQL", "pg": "PostgreSQL",
        "postgresql": "PostgreSQL", "pymongo": "MongoDB", "mongoose": "MongoDB", "mysql": "MySQL",
        "mysql2": "MySQL", "mysql-connector-python": "MySQL", "mysql-connector-java": "MySQL", "sqlite3": "SQLite",
        "redis": "Redis", "prisma": "Prisma", "@prisma/client": "Prisma", "firebase": "Firebase",
        "firebase-admin": "Firebase", "@supabase/supabase-js": "Supabase", "supabase": "Supabase",
        "sequelize": "Sequelize", "hibernate": "Hibernate",
    },
    "external": {
        "requests": "HTTP calls (requests)", "httpx": "HTTP calls (httpx)", "axios": "HTTP calls (axios)",
        "boto3": "AWS", "stripe": "Stripe", "twilio": "Twilio", "razorpay": "Razorpay",
    },
    "testing": {
        "pytest": "pytest", "unittest": "unittest", "jest": "Jest", "mocha": "Mocha", "junit": "JUnit",
        "cypress": "Cypress", "@playwright/test": "Playwright", "playwright": "Playwright", "selenium": "Selenium",
        "vitest": "Vitest",
    },
}
TEXT_MANIFESTS = ("pom.xml", "build.gradle", "build.gradle.kts", "pubspec.yaml", "go.mod", "Cargo.toml", "Gemfile",
                  "composer.json")
INFRA_FILES = [
    ("Dockerfile", "Docker"), ("docker-compose.yml", "Docker Compose"), ("docker-compose.yaml", "Docker Compose"),
    ("compose.yaml", "Docker Compose"), (".gitlab-ci.yml", "GitLab CI"), ("Jenkinsfile", "Jenkins"),
    ("vercel.json", "Vercel"), ("netlify.toml", "Netlify"), ("Procfile", "Heroku-style deploy"),
    ("render.yaml", "Render"), ("nginx.conf", "Nginx"), ("Makefile", "Makefile"), ("tox.ini", "tox"),
    (".pre-commit-config.yaml", "pre-commit hooks"), (".env.example", "Environment config"),
]
PY_IMPORT = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_]\w*)", re.M)
JS_IMPORT = re.compile(r"""(?:from\s+|require\(\s*)['"]((?:@[\w.-]+/)?[\w.-]+)""")
REQ_LINE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)", re.M)


def _dependency_names(ctx) -> tuple[set[str], list[str], str]:
    root, names, manifests, loose = ctx.root, set(), [], ""
    for name in ("requirements.txt", "requirements-dev.txt"):
        text = read_text(root, name)
        if text:
            manifests.append(name)
            names |= {m.lower().replace("_", "-") for m in REQ_LINE.findall(text)}
    text = read_text(root, "pyproject.toml")
    if text:
        manifests.append("pyproject.toml")
        names |= {m.lower().replace("_", "-") for m in re.findall(r"""["']([A-Za-z0-9][A-Za-z0-9._-]*)""", text)}
    for file in walk(root):
        rel = file.relative_to(root).as_posix()
        if file.name == "package.json" and rel.count("/") <= 2:
            try:
                data = json.loads(read_text(root, rel) or "{}")
            except ValueError:
                continue
            manifests.append(rel)
            for key in ("dependencies", "devDependencies"):
                names |= {str(k).lower() for k in (data.get(key) or {})}
        elif file.name in TEXT_MANIFESTS and rel.count("/") <= 2:
            manifests.append(rel)
            loose += read_text(root, rel).lower() + "\n"
    for source in ctx.sources:
        if source.lang == "python":
            names |= {m.lower() for m in PY_IMPORT.findall(source.text)}
        elif source.lang in ("javascript", "typescript"):
            names |= {m.lower() for m in JS_IMPORT.findall(source.text)}
    return names, manifests[:12], loose


def _tree(ctx) -> tuple[list[dict], int, int]:
    lines = {s.path: len(s.lines) for s in ctx.sources}
    top: dict[str, dict] = {}
    folders, total = set(), 0
    for file in walk(ctx.root):
        parts = file.relative_to(ctx.root).parts
        rel = "/".join(parts)
        total += 1
        if len(parts) > 1:
            folders.add("/".join(parts[:-1]))
        node = top.setdefault(parts[0], {"name": parts[0], "kind": "dir" if len(parts) > 1 else "file",
                                         "files": 0, "lines": 0, "children": {}})
        node["files"] += 1
        node["lines"] += lines.get(rel, 0)
        if len(parts) > 1:
            child = node["children"].setdefault(parts[1], {"name": parts[1], "kind": "dir" if len(parts) > 2 else "file",
                                                           "files": 0, "lines": 0})
            child["files"] += 1
            child["lines"] += lines.get(rel, 0)
    rows = sorted(top.values(), key=lambda n: (n["kind"] != "dir", -n["lines"], n["name"].lower()))[:30]
    for row in rows:
        children = sorted(row["children"].values(), key=lambda n: (n["kind"] != "dir", -n["lines"], n["name"].lower()))
        row["more"] = max(0, len(children) - 10)
        row["children"] = children[:10]
    return rows, total, len(folders)


def run(ctx) -> tuple[str, dict]:
    by_lang: dict[str, dict] = defaultdict(lambda: {"files": 0, "lines": 0})
    for source in ctx.sources:
        by_lang[source.lang]["files"] += 1
        by_lang[source.lang]["lines"] += len(source.lines)
    total_lines = sum(v["lines"] for v in by_lang.values()) or 1
    languages = sorted(
        ({"name": LANG_LABEL.get(k, k), "files": v["files"], "lines": v["lines"],
          "pct": round(100 * v["lines"] / total_lines, 1)} for k, v in by_lang.items()),
        key=lambda r: -r["lines"],
    )

    names, manifests, loose = _dependency_names(ctx)
    found: dict[str, list[str]] = {key: [] for key, _ in LAYERS}
    for layer, known in KNOWN.items():
        for key, label in known.items():
            if (key in names or (loose and key in loose)) and label not in found[layer]:
                found[layer].append(label)
    lang_names = {row["name"] for row in languages}
    if not found["frontend"] and lang_names & {"HTML", "CSS"}:
        found["frontend"].append("HTML/CSS pages")

    root = ctx.root
    for file_name, label in INFRA_FILES:
        if (root / file_name).is_file() and label not in found["infra"]:
            found["infra"].append(label)
    if (root / ".github" / "workflows").is_dir():
        found["infra"].append("GitHub Actions")
    if any(p.suffix == ".tf" for p in root.glob("*.tf")) or (root / "terraform").is_dir():
        found["infra"].append("Terraform")
    if (root / "k8s").is_dir() or (root / "kubernetes").is_dir():
        found["infra"].append("Kubernetes")

    tree, total_files, folder_count = _tree(ctx)
    layers = [{"key": key, "title": title, "items": found[key]} for key, title in LAYERS if found[key]]
    tool_count = sum(len(layer["items"]) for layer in layers)
    facts = {"tree": tree, "total_files": total_files, "folders": folder_count, "languages": languages,
             "layers": layers, "manifests": manifests}
    ctx.facts["structure"] = facts
    top_lang = f"{languages[0]['name']} {languages[0]['pct']}%" if languages else "no source code"
    return f"{total_files} files in {folder_count} folders · {top_lang} · {tool_count} tools and frameworks found", facts
