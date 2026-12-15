"""The test sandbox: reading each runner's summary, and a real JavaScript run when Docker is available."""
import json

import pytest

from app.pipeline import sandbox


def test_reads_the_summary_of_each_javascript_runner():
    assert sandbox._js_counts("Tests:       1 failed, 3 passed, 4 total")["passed"] == 3
    vitest = sandbox._js_counts(" Test Files  1 failed (1)\n      Tests  2 failed | 5 passed | 1 skipped (8)")
    assert (vitest["passed"], vitest["failed"], vitest["skipped"]) == (5, 2, 1)
    mocha = sandbox._js_counts("  4 passing (12ms)\n  1 failing")
    assert (mocha["passed"], mocha["failed"]) == (4, 1)
    node = sandbox._js_counts("# tests 3\n# pass 2\n# fail 1\n")
    assert (node["passed"], node["failed"]) == (2, 1)
    assert sandbox._js_counts("npm error Missing script") is None


def test_picks_a_fixed_test_command_from_package_json():
    assert sandbox._js_command({"scripts": {"test": "react-scripts test"}})[0].endswith("--watchAll=false")
    assert sandbox._js_command({"devDependencies": {"vitest": "1"}})[0] == "npx --no-install vitest run"
    assert sandbox._js_command({"scripts": {"test": "ng test"}})[0] is None
    assert sandbox._js_command({"scripts": {"test": 'echo "Error: no test specified" && exit 1'}})[0] is None


def test_maven_totals_ignore_the_per_class_lines():
    assert sandbox.MAVEN_TOTAL.search("[ERROR] Tests run: 4, Failures: 1, Errors: 0, Skipped: 0")
    assert not sandbox.MAVEN_TOTAL.search("[INFO] Tests run: 4, Failures: 1, Errors: 0, Skipped: 0, Time elapsed: 0.05 s -- in demo.CalcTest")


def test_folders_with_odd_names_are_refused():
    assert sandbox._safe("") and sandbox._safe("frontend/app")
    assert not sandbox._safe("../outside") and not sandbox._safe("a//b")


def test_javascript_tests_run_in_the_sandbox_without_internet(tmp_path):
    if "javascript" not in sandbox.available(refresh=True):
        pytest.skip("Docker or the JavaScript sandbox image is not available")
    web = tmp_path / "web"
    web.mkdir()
    (web / "package.json").write_text(json.dumps({"name": "demo", "scripts": {"test": "node --test"}}))
    (web / "calc.test.js").write_text(
        "const test = require('node:test'), assert = require('node:assert')\n"
        "test('adds', () => assert.equal(1 + 1, 2))\n"
        "test('wrong on purpose', () => assert.equal(1 + 1, 3))\n"
        "test('no internet', async () => { await assert.rejects(fetch('https://example.com')) })\n")
    out = sandbox.run_tests(tmp_path, "pytest", ["javascript"])
    assert out["executed"] and (out["passed"], out["failed"]) == (2, 1), out
    assert out["runs"][0]["folder"] == "web" and out["runs"][0]["language"] == "JavaScript"


def test_gradle_projects_are_found_and_android_is_told_apart(tmp_path):
    (tmp_path / "api").mkdir()
    (tmp_path / "api" / "build.gradle").write_text("plugins { id 'java' }")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "build.gradle.kts").write_text('plugins { id("com.android.application") }')
    assert not sandbox._uses_android(tmp_path / "api") and sandbox._uses_android(tmp_path / "app")
    suite = sandbox.SUITE.findall('<?xml version="1.0"?>\n<testsuite name="demo.CalcTest" tests="4" skipped="0" failures="1" errors="0">')
    assert len(suite) == 1 and 'failures="1"' in suite[0]


def test_reads_the_summary_of_each_dotnet_runner():
    classic = ("Passed!  - Failed:     0, Passed:     3, Skipped:     0, Total:     3, Duration: 5 ms - A.Tests.dll (net8.0)\n"
               "Failed!  - Failed:     1, Passed:     4, Skipped:     1, Total:     6, Duration: 9 ms - B.Tests.dll (net8.0)")
    assert sandbox._dotnet_counts(classic) == {"passed": 7, "failed": 1, "errors": 0, "skipped": 1}
    newer = "Test run summary: Passed!\n  total: 5\n  failed: 0\n  succeeded: 5\n  skipped: 0"
    assert sandbox._dotnet_counts(newer) == {"passed": 5, "failed": 0, "errors": 0, "skipped": 0}
    assert sandbox._dotnet_counts("Build FAILED.") is None


def test_dotnet_files_skip_build_folders(tmp_path):
    for path in ("App.sln", "src/App/App.csproj", "src/App/bin/Debug/App.csproj", "node_modules/x/Y.csproj"):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("<Project/>")
    found = [p.relative_to(tmp_path).as_posix() for p in sandbox.dotnet_files(tmp_path, (".sln", ".csproj"))]
    assert found == ["App.sln", "src/App/App.csproj"]


def test_dotnet_tests_run_in_the_sandbox_without_internet(tmp_path):
    if "dotnet" not in sandbox.available(refresh=True):
        pytest.skip("Docker or the .NET sandbox image is not available")
    calc = tmp_path / "Calc.Tests"
    calc.mkdir()
    (calc / "Calc.Tests.csproj").write_text(
        '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net11.0</TargetFramework>'
        "<ImplicitUsings>enable</ImplicitUsings></PropertyGroup><ItemGroup>"
        '<PackageReference Include="Microsoft.NET.Test.Sdk" Version="17.12.0" />'
        '<PackageReference Include="xunit" Version="2.9.2" />'
        '<PackageReference Include="xunit.runner.visualstudio" Version="2.8.2" /></ItemGroup></Project>')
    (calc / "CalcTests.cs").write_text(
        "using Xunit;\npublic class CalcTests {\n"
        "  [Fact] public void Adds() => Assert.Equal(2, 1 + 1);\n"
        "  [Fact] public void WrongOnPurpose() => Assert.Equal(3, 1 + 1);\n"
        "  [Fact] public async Task NoInternet() => await Assert.ThrowsAnyAsync<Exception>("
        "() => new HttpClient().GetStringAsync(\"https://example.com\"));\n}\n")
    out = sandbox.run_tests(tmp_path, "pytest", ["dotnet"])
    assert out["executed"] and (out["passed"], out["failed"]) == (2, 1), out
    assert out["runs"][0]["folder"] == "Calc.Tests" and out["runs"][0]["language"] == ".NET"


def test_only_program_files_count_as_code():
    from app.pipeline.files import has_code
    assert not has_code(["README.md", "LICENSE", "docs/plan.pdf", "data/students.csv", "logo.png"])
    assert has_code(["README.md", "src/App.java"]) and has_code(["index.html"])
