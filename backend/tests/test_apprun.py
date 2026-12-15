"""Choosing how to start a project, and the code quality checklist. Neither needs Docker."""
import json
from types import SimpleNamespace

from app.pipeline import apprun, quality
from app.pipeline.files import load_sources


def _plan(root):
    return apprun.plan(root, load_sources(root))


def test_each_kind_of_project_gets_the_right_start_plan(tmp_path):
    web = tmp_path / "a" / "client"
    web.mkdir(parents=True)
    (web / "package.json").write_text(json.dumps({"scripts": {"build": "vite build"}, "devDependencies": {"vite": "5"}}))
    spec, _ = _plan(tmp_path / "a")
    assert spec["kind"] == "Web front end" and spec["folder"] == "client" and spec["start"] == "node /opt/serve.js"

    flask = tmp_path / "b"
    flask.mkdir()
    (flask / "app.py").write_text("from flask import Flask\napp = Flask(__name__)\n")
    spec, _ = _plan(flask)
    assert spec["kind"] == "Flask app" and spec["env"]["APP_FILE"] == "app.py" and "$APP_FILE" in spec["start"]

    api = tmp_path / "c"
    api.mkdir()
    (api / "main.py").write_text("from fastapi import FastAPI\nservice = FastAPI()\n")
    spec, _ = _plan(api)
    assert spec["kind"] == "FastAPI app" and spec["env"]["APP_TARGET"] == "main:service"

    site = tmp_path / "d"
    site.mkdir()
    (site / "index.html").write_text("<h1>Hello</h1>")
    assert _plan(site)[0]["kind"] == "Website (plain HTML)"

    tool = tmp_path / "e"
    tool.mkdir()
    (tool / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    spec, why = _plan(tool)
    assert spec is None and "no web page" in why


def test_names_from_the_project_never_enter_a_command(tmp_path):
    (tmp_path / "app;rm -rf x.py").write_text("from flask import Flask\napp = Flask(__name__)\n")
    spec, _ = _plan(tmp_path)
    assert spec is None or ";" not in spec["start"]


def test_quality_checklist_measures_and_judges_each_parameter(tmp_path):
    (tmp_path / "README.md").write_text("# Demo\n")
    (tmp_path / ".env").write_text("KEY=1\n")
    body = "".join(f"    if a > {i}:\n        a += {i}\n" for i in range(40))
    (tmp_path / "calc.py").write_text(f"def long_one(a):\n{body}    return a\n\n\ndef risky():\n    try:\n        return 1\n    except:\n        pass\n\n\ndef later():\n    \"\"\"Planned.\"\"\"\n    pass\n")
    (tmp_path / "api.js").write_text("function save(item) {\n  // TODO\n}\n\nfunction load(id) {\n  return items[id]\n}\n")
    ctx = SimpleNamespace(root=tmp_path, sources=load_sources(tmp_path))
    facts = {"review": {"tools": ["Ruff"], "per_kloc": 2, "findings": [], "secrets": 0, "security_high": 0,
                        "avg_complexity": 4, "max_complexity": 41, "code_files": 1},
             "tests": {"test_functions": 0, "ratio": 0, "ci_configured": False}}
    out = quality.build(ctx, facts)
    items = {i["name"]: i for g in out["groups"] for i in g["items"]}
    assert items["Longest function"]["status"] == "warn" and "long_one" in items["Longest function"]["where"]
    assert items["Errors that are silently ignored (empty catch / bare except)"]["measured"] == 1
    assert items["A .env file committed to the repository"]["status"] == "bad"
    assert items["Automated test cases"]["status"] == "bad"
    assert items["Tests that pass in the sandbox"]["status"] == "na"
    done = out["completeness"]
    assert (done["functions"], done["implemented"]) == (5, 3)
    assert {x["name"] for x in done["not_implemented"]} == {"later", "save"}
    assert out["checked"] == out["met"] + out["partly"] + out["missed"] and len(out["groups"]) == 7


def test_database_and_sign_in_details_are_read_from_the_project(tmp_path):
    from app.pipeline import database
    shop = tmp_path / "shop"
    shop.mkdir()
    (shop / "db.php").write_text('<?php $conn = mysqli_connect("localhost", "root", "", "shopdb");')
    (shop / "shopdb.sql").write_text("CREATE TABLE t (id INT);")
    found = database.detect(shop)
    assert (found["kind"], found["user"], found["password"], found["name"]) == ("mysql", "root", "", "shopdb")
    assert [f.name for f in found["sql_files"]] == ["shopdb.sql"]

    api = tmp_path / "api"
    (api / "src/main/resources").mkdir(parents=True)
    (api / "src/main/resources/application.properties").write_text(
        "spring.datasource.url=jdbc:postgresql://localhost:5432/hostel\nspring.datasource.username=campus\nspring.datasource.password=s3cret\n")
    found = database.detect(api)
    assert (found["kind"], found["user"], found["password"], found["name"]) == ("postgres", "campus", "s3cret", "hostel")

    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "server.js").write_text("const mongoose = require('mongoose')\nmongoose.connect('mongodb://localhost:27017/notesdb')\n")
    assert database.detect(notes)["kind"] == "mongo" and database.detect(notes)["name"] == "notesdb"

    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    assert database.detect(plain) is None


def test_unsafe_database_names_fall_back_to_defaults(tmp_path):
    from app.pipeline import database
    (tmp_path / "db.php").write_text("""<?php $c = mysqli_connect("localhost", "ro'ot; DROP", "p w", "x`; --");""")
    found = database.detect(tmp_path)
    assert database.NAME.match(found["user"]) and database.NAME.match(found["name"]) and database.PASSWORD.match(found["password"])
    assert not any(ch in found["user"] + found["name"] + found["password"] for ch in "'`\" ;")


def test_php_projects_get_a_start_plan(tmp_path):
    (tmp_path / "index.php").write_text("<?php echo 'hi';")
    (tmp_path / "about.php").write_text("<?php echo 'about';")
    spec, _ = _plan(tmp_path)
    assert spec["kind"] == "PHP site" and spec["start"] == "php -S 0.0.0.0:8080" and spec["path"] == "/"


def test_aspnet_apps_get_a_start_plan_and_test_projects_do_not(tmp_path):
    (tmp_path / "Api").mkdir()
    (tmp_path / "Api" / "Api.csproj").write_text(
        '<Project Sdk="Microsoft.NET.Sdk.Web"><ItemGroup><PackageReference Include="Swashbuckle.AspNetCore" /></ItemGroup></Project>')
    (tmp_path / "Api" / "Program.cs").write_text("var app = WebApplication.Create(args); app.Run();")
    (tmp_path / "Api.Tests").mkdir()
    (tmp_path / "Api.Tests" / "Api.Tests.csproj").write_text(
        '<Project Sdk="Microsoft.NET.Sdk.Web"><ItemGroup><PackageReference Include="Microsoft.NET.Test.Sdk" /></ItemGroup></Project>')
    spec, _ = _plan(tmp_path)
    assert spec["kind"] == "ASP.NET app (.NET)" and spec["folder"] == "Api" and spec["path"] == "/swagger"
    assert spec["env"]["DOTNET_TARGET"] == "Api.csproj" and "$DOTNET_TARGET" in spec["start"]
