from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import sys

SCRIPT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPT_DIR))

from sysmlv2_validate import (  # noqa: E402
    ResolutionContext,
    ValidationConfig,
    ValidationIssue,
    ValidationResult,
    collect_model_files,
    first_qualified_segment,
    is_probable_path_import,
    load_bundled_library_packages,
    main,
    resolve_path_import,
    resolve_qualified_import,
    scan_and_clean,
    strip_outer_quotes,
    validate_paths,
)


class SysMLv2ValidatorTests(unittest.TestCase):
    def write(self, root: Path, rel: str, content: str) -> Path:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_valid_single_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = self.write(
                root,
                "main.sysml",
                """
package Demo {
    part def Engine;
}
""".strip()
                + "\n",
            )

            result = validate_paths([model], ValidationConfig(extra_roots=[], strict_imports=True))
            self.assertEqual(result.error_count, 0)

    def test_unclosed_delimiter_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = self.write(
                root,
                "broken.sysml",
                """
package Broken {
    part def Engine;
""".strip()
                + "\n",
            )

            result = validate_paths([model], ValidationConfig(extra_roots=[], strict_imports=True))
            self.assertGreaterEqual(result.error_count, 1)
            self.assertTrue(any("Unclosed opening delimiter" in i.message for i in result.issues))

    def test_unterminated_quoted_token_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = self.write(
                root,
                "broken.sysml",
                """
package Broken {
    attribute def Name {
        doc "unterminated
    }
}
""".strip()
                + "\n",
            )

            result = validate_paths([model], ValidationConfig(extra_roots=[], strict_imports=True))
            self.assertGreaterEqual(result.error_count, 1)
            self.assertTrue(any(i.code == "UNTERMINATED_QUOTED_TOKEN" for i in result.issues))

    def test_cross_file_qualified_import_resolved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = self.write(
                root,
                "pkg_a.sysml",
                """
package PackageA {
    part def Engine;
}
""".strip()
                + "\n",
            )
            b = self.write(
                root,
                "pkg_b.sysml",
                """
package PackageB {
    private import PackageA::*;
    part def Vehicle;
}
""".strip()
                + "\n",
            )

            result = validate_paths([b], ValidationConfig(extra_roots=[root], strict_imports=True))
            self.assertEqual(result.error_count, 0)
            self.assertGreaterEqual(result.resolved_imports, 1)
            self.assertIn(str(a), result.validated_files)

    def test_missing_qualified_import_strict_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b = self.write(
                root,
                "pkg_b.sysml",
                """
package PackageB {
    private import MissingPkg::*;
    part def Vehicle;
}
""".strip()
                + "\n",
            )

            result = validate_paths([b], ValidationConfig(extra_roots=[root], strict_imports=True))
            self.assertGreaterEqual(result.error_count, 1)
            self.assertTrue(any(i.code == "UNRESOLVED_QUALIFIED_IMPORT" for i in result.issues))

    def test_path_import_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(
                root,
                "defs/common.sysml",
                """
package CommonDefs {
    part def Shared;
}
""".strip()
                + "\n",
            )
            main = self.write(
                root,
                "main.sysml",
                """
package Main {
    private import "defs/common.sysml";
    part def UsesCommon;
}
""".strip()
                + "\n",
            )

            result = validate_paths([main], ValidationConfig(extra_roots=[root], strict_imports=True))
            self.assertEqual(result.error_count, 0)
            self.assertGreaterEqual(result.resolved_imports, 1)

    def test_directory_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(
                root,
                "a.sysml",
                """
package A {
    part def A1;
}
""".strip()
                + "\n",
            )
            self.write(
                root,
                "b.sysml",
                """
package B {
    private import A::*;
}
""".strip()
                + "\n",
            )

            result = validate_paths([root], ValidationConfig(extra_roots=[], strict_imports=True))
            self.assertEqual(result.error_count, 0)
            self.assertEqual(len(result.validated_files), 2)

    def test_builtin_library_import_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = self.write(
                root,
                "main.sysml",
                """
package Demo {
    private import ScalarValues::*;
}
""".strip()
                + "\n",
            )

            result = validate_paths([model], ValidationConfig(extra_roots=[root], strict_imports=True))
            self.assertEqual(result.error_count, 0)
            self.assertGreaterEqual(result.resolved_imports, 1)

    def test_no_model_files_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing"
            result = validate_paths([missing], ValidationConfig(extra_roots=[], strict_imports=True))
            self.assertEqual(result.error_count, 1)
            self.assertEqual(result.issues[0].code, "NO_MODEL_FILES")

    def test_unresolved_path_import_is_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = self.write(
                root,
                "main.sysml",
                """
package Main {
    private import "defs/not-found.sysml";
}
""".strip()
                + "\n",
            )

            result = validate_paths([model], ValidationConfig(extra_roots=[root], strict_imports=True))
            self.assertGreaterEqual(result.error_count, 1)
            self.assertTrue(any(issue.code == "UNRESOLVED_IMPORT_PATH" for issue in result.issues))

    def test_unresolved_qualified_import_warning_when_non_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = self.write(
                root,
                "main.sysml",
                """
package Main {
    private import MissingNamespace::*;
}
""".strip()
                + "\n",
            )

            result = validate_paths([model], ValidationConfig(extra_roots=[root], strict_imports=False))
            self.assertEqual(result.error_count, 0)
            self.assertGreaterEqual(result.warning_count, 1)
            self.assertEqual(result.exit_code, 0)

    def test_no_follow_imports_keeps_target_set(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            imported = self.write(
                root,
                "imported.sysml",
                """
package ImportedPkg {
    part def X;
}
""".strip()
                + "\n",
            )
            main_file = self.write(
                root,
                "main.sysml",
                """
package Main {
    private import ImportedPkg::*;
}
""".strip()
                + "\n",
            )

            result = validate_paths(
                [main_file],
                ValidationConfig(extra_roots=[root], strict_imports=True, follow_imports=False),
            )
            self.assertEqual(result.error_count, 0)
            self.assertNotIn(str(imported), result.validated_files)

    def test_main_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = self.write(
                root,
                "main.sysml",
                """
package Main {
    private import MissingPkg::*;
}
""".strip()
                + "\n",
            )

            stdout = io.StringIO()
            stderr = io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                exit_code = main(
                    [
                        str(model),
                        "--root",
                        str(root),
                        "--strict-imports",
                        "--format",
                        "json",
                        "--no-builtin-library",
                        "--engine",
                        "lightweight",
                    ]
                )

            payload = json.loads(stdout.getvalue())
            self.assertEqual(exit_code, 1)
            self.assertEqual(payload["exit_code"], 1)
            self.assertGreaterEqual(payload["error_count"], 1)
            self.assertEqual(payload["warning_count"], 0)

    def test_main_text_output_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = self.write(
                root,
                "ok.sysml",
                """
package OkPkg {
    part def Sample;
}
""".strip()
                + "\n",
            )

            stdout = io.StringIO()
            stderr = io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                exit_code = main([str(model), "--format", "text", "--root", str(root), "--no-builtin-library", "--engine", "lightweight"])

            self.assertEqual(exit_code, 0)
            self.assertIn("Validated", stdout.getvalue())
            self.assertEqual("", stderr.getvalue())

    def test_main_text_inline_success(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            exit_code = main(["--text", "package Inline { part def A; }", "--format", "json", "--no-builtin-library", "--engine", "lightweight"])

        payload = json.loads(stdout.getvalue())
        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["error_count"], 0)
        self.assertEqual(payload["warning_count"], 0)
        self.assertEqual("", stderr.getvalue())

    def test_main_stdin_success(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch("sysmlv2_validate.sys.stdin", io.StringIO("package FromStdin { part def X; }\n")):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                exit_code = main(["--stdin", "--format", "json", "--no-builtin-library", "--engine", "lightweight"])

        payload = json.loads(stdout.getvalue())
        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["error_count"], 0)
        self.assertEqual("", stderr.getvalue())

    def test_main_extract_fenced_success(self) -> None:
        fenced = """Some text
```sysml
package Fenced {
  part def Y;
}
```
other"""
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            exit_code = main(["--text", fenced, "--extract-fenced", "--format", "json", "--no-builtin-library", "--engine", "lightweight"])

        payload = json.loads(stdout.getvalue())
        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["error_count"], 0)
        self.assertEqual("", stderr.getvalue())

    def test_main_extract_fenced_missing_block_error(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            exit_code = main(["--text", "no fenced block here", "--extract-fenced", "--engine", "lightweight"])

        self.assertEqual(exit_code, 2)
        self.assertIn("No fenced Markdown code block", stderr.getvalue())

    def test_main_no_inputs_error(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            exit_code = main(["--engine", "lightweight"])

        self.assertEqual(exit_code, 2)
        self.assertIn("Provide at least one path", stderr.getvalue())

    def test_main_official_missing_command_error(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch("sysmlv2_validate.discover_official_validator_command", return_value=None):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                exit_code = main(["--text", "package Demo { part def A; }"])

        self.assertEqual(exit_code, 2)
        self.assertIn("Official SysML validator command not found", stderr.getvalue())

    def test_main_official_json_success(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()

        completed = subprocess.CompletedProcess(
            args=["validate-sysml", "snippet.sysml"],
            returncode=0,
            stdout="snippet.sysml:1:1: warning: demo warning\n",
            stderr="",
        )

        with patch("sysmlv2_validate.discover_official_validator_command", return_value=["validate-sysml"]):
            with patch("sysmlv2_validate.subprocess.run", return_value=completed):
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    exit_code = main(["--text", "package Demo { part def A; }", "--format", "json", "--engine", "official"])

        payload = json.loads(stdout.getvalue())
        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["warning_count"], 1)
        self.assertEqual(payload["error_count"], 0)
        self.assertEqual("", stderr.getvalue())

    def test_main_official_text_passthrough(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()

        completed = subprocess.CompletedProcess(
            args=["validate-sysml", "snippet.sysml"],
            returncode=1,
            stdout="",
            stderr="snippet.sysml:2:4: error: demo error\n",
        )

        with patch("sysmlv2_validate.discover_official_validator_command", return_value=["validate-sysml"]):
            with patch("sysmlv2_validate.subprocess.run", return_value=completed):
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    exit_code = main(["--text", "package Demo {", "--engine", "official"])

        self.assertEqual(exit_code, 1)
        self.assertIn("demo error", stderr.getvalue())
        self.assertIn("Validated 1 file(s)", stderr.getvalue())

    def test_malformed_import_missing_terminator(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = self.write(
                root,
                "broken.sysml",
                """
package Broken {
    private import MissingPkg::*
}
""".strip()
                + "\n",
            )

            result = validate_paths([model], ValidationConfig(extra_roots=[root], strict_imports=True))
            self.assertGreaterEqual(result.error_count, 1)
            self.assertTrue(any(issue.code == "MALFORMED_IMPORT" for issue in result.issues))

    def test_recursive_import_with_all_keyword(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(
                root,
                "pkg_a.sysml",
                """
package PackageA {
    part def X;
}
""".strip()
                + "\n",
            )
            model = self.write(
                root,
                "main.sysml",
                """
package Main {
    private import all PackageA::**;
}
""".strip()
                + "\n",
            )

            result = validate_paths([model], ValidationConfig(extra_roots=[root], strict_imports=True))
            self.assertEqual(result.error_count, 0)
            self.assertGreaterEqual(result.resolved_imports, 1)

    def test_invalid_utf8_file_reports_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad = root / "bad.sysml"
            bad.write_bytes(b"\xff\xfe\xfd")

            result = validate_paths([root], ValidationConfig(extra_roots=[], strict_imports=True))
            self.assertGreaterEqual(result.error_count, 1)
            self.assertTrue(any(issue.code == "INVALID_ENCODING" for issue in result.issues))

    def test_scan_and_clean_comment_and_escape_paths(self) -> None:
        text = "package Demo { // note\n /* block */ 'ab' } )\n"
        cleaned, issues = scan_and_clean(Path("x.sysml"), text)
        self.assertEqual(len(cleaned), len(text))
        self.assertTrue(any(issue.code == "UNMATCHED_CLOSING_DELIMITER" for issue in issues))

    def test_scan_and_clean_unterminated_block_comment_and_string(self) -> None:
        _, comment_issues = scan_and_clean(Path("x.sysml"), "package X { /* open")
        _, string_issues = scan_and_clean(Path("x.sysml"), "package X { 'open")
        self.assertTrue(any(issue.code == "UNTERMINATED_BLOCK_COMMENT" for issue in comment_issues))
        self.assertTrue(any(issue.code == "UNTERMINATED_QUOTED_TOKEN" for issue in string_issues))

    def test_scan_and_clean_escaped_character_in_quote(self) -> None:
        text = 'package X { "a\\\\nb"; }'
        cleaned, issues = scan_and_clean(Path("x.sysml"), text)
        self.assertEqual(len(cleaned), len(text))
        self.assertEqual(issues, [])

    def test_collect_model_files_skips_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing"
            self.assertEqual(collect_model_files([missing]), [])

    def test_load_bundled_library_packages_fallback_when_index_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            library_root = root / "sysml.library"
            library_root.mkdir(parents=True, exist_ok=True)
            (library_root / "lib.sysml").write_text("package FallbackPkg { }\\n", encoding="utf-8")
            index_file = root / "package-index.json"
            index_file.write_text("{invalid json", encoding="utf-8")

            with patch("sysmlv2_validate.bundled_library_root", return_value=library_root), patch(
                "sysmlv2_validate.bundled_library_index_file", return_value=index_file
            ):
                packages = load_bundled_library_packages()

            self.assertIn("FallbackPkg", packages)

    def test_resolution_helpers(self) -> None:
        self.assertFalse(is_probable_path_import("   "))
        self.assertEqual(strip_outer_quotes("'Pkg Name'"), "Pkg Name")
        self.assertEqual(first_qualified_segment("'Pkg Name'::Part"), "Pkg Name")

        context = ResolutionContext(
            project_package_to_files={"ProjPkg": {Path("/tmp/proj.sysml")}},
            library_packages={"LibPkg"},
            stem_to_files={"StemPkg": {Path("/tmp/stem.sysml")}},
            search_roots=[Path("/tmp")],
        )

        resolved_proj, _, _ = resolve_qualified_import("ProjPkg::A", context)
        resolved_lib, _, _ = resolve_qualified_import("LibPkg::A", context)
        resolved_stem, _, _ = resolve_qualified_import("StemPkg::A", context)
        unresolved, _, reason = resolve_qualified_import("", context)
        self.assertTrue(resolved_proj and resolved_lib and resolved_stem)
        self.assertFalse(unresolved)
        self.assertIn("empty", reason.lower())

    def test_resolve_path_import_variants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = root / "main.sysml"
            model.write_text("package Main {}\\n", encoding="utf-8")

            (root / "defs").mkdir()
            (root / "defs" / "a.sysml").write_text("package A {}\\n", encoding="utf-8")
            (root / "ns").mkdir()
            (root / "ns" / "b.sysml").write_text("package B {}\\n", encoding="utf-8")

            self.assertIsNone(resolve_path_import("", model, [root]))
            self.assertIsNotNone(resolve_path_import('"defs/a.sysml"', model, [root]))
            self.assertIsNotNone(resolve_path_import('"ns::b"', model, [root]))

    def test_validation_issue_and_result_helpers(self) -> None:
        issue_warn = ValidationIssue("f.sysml", 1, 1, "warning", "warn", "W001")
        issue_err = ValidationIssue("f.sysml", 2, 1, "error", "err", "E001")
        result = ValidationResult(
            validated_files=["f.sysml"],
            indexed_files=["f.sysml"],
            issues=[issue_warn, issue_err],
            resolved_imports=1,
            unresolved_imports=1,
        )
        self.assertIn("W001", issue_warn.to_text())
        self.assertEqual(issue_err.to_dict()["code"], "E001")
        self.assertEqual(result.warning_count, 1)
        self.assertEqual(result.error_count, 1)
        self.assertEqual(result.exit_code, 1)



class OfficialValidatorIntegrationTests(unittest.TestCase):
    SKIP_OFFICIAL = os.getenv("SYSML_V2_SKIP_OFFICIAL_INTEGRATION", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    OFFICIAL_WRAPPER = SCRIPT_DIR.parent / "assets" / "official-validator" / "validate-sysml"
    VALIDATOR_SCRIPT = SCRIPT_DIR / "sysmlv2_validate.py"

    @classmethod
    def setUpClass(cls) -> None:
        if cls.SKIP_OFFICIAL:
            raise unittest.SkipTest("Set SYSML_V2_SKIP_OFFICIAL_INTEGRATION=0 to run official integration tests.")
        if not cls.OFFICIAL_WRAPPER.exists() or not os.access(cls.OFFICIAL_WRAPPER, os.X_OK):
            raise unittest.SkipTest(f"Official validator wrapper not executable: {cls.OFFICIAL_WRAPPER}")

    def write(self, root: Path, rel: str, content: str) -> Path:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def run_official_json(self, paths: list[Path]) -> tuple[subprocess.CompletedProcess[str], dict[str, object]]:
        command = [
            "python3",
            str(self.VALIDATOR_SCRIPT),
            *[str(path) for path in paths],
            "--engine",
            "official",
            "--format",
            "json",
            "--official-command",
            str(self.OFFICIAL_WRAPPER),
        ]
        completed = subprocess.run(command, capture_output=True, text=True)
        self.assertTrue(
            completed.stdout.strip(),
            msg=f"Expected JSON output on stdout, got empty stdout. stderr was:\n{completed.stderr}",
        )
        return completed, json.loads(completed.stdout)

    def test_official_private_import_visibility_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p2 = self.write(
                root,
                "p2.sysml",
                """
package P2 {
    part def A;
}
""".strip()
                + "\n",
            )
            main = self.write(
                root,
                "private_visibility_fail.sysml",
                """
package P1 {
    private import P2::*;
}

package P3 {
    part y: A;
    part y1: P2::A;
}
""".strip()
                + "\n",
            )

            completed, payload = self.run_official_json([main, p2])
            self.assertEqual(completed.returncode, 1)
            self.assertGreaterEqual(int(payload["error_count"]), 1)
            self.assertTrue(
                any(
                    "private_visibility_fail.sysml" in str(issue.get("path", ""))
                    for issue in payload.get("issues", [])
                    if isinstance(issue, dict)
                )
            )

    def test_official_missing_brace_syntax_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            broken = self.write(
                root,
                "syntax_missing_brace.sysml",
                """
package Broken {
    part def Engine;
""".strip()
                + "\n",
            )

            completed, payload = self.run_official_json([broken])
            self.assertEqual(completed.returncode, 1)
            self.assertGreaterEqual(int(payload["error_count"]), 1)
            self.assertTrue(
                any(
                    "syntax_missing_brace.sysml" in str(issue.get("path", ""))
                    for issue in payload.get("issues", [])
                    if isinstance(issue, dict)
                )
            )

    def test_official_unknown_type_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            unknown = self.write(
                root,
                "unknown_type_fail.sysml",
                """
package Broken {
    part x: DoesNotExist;
}
""".strip()
                + "\n",
            )

            completed, payload = self.run_official_json([unknown])
            self.assertEqual(completed.returncode, 1)
            self.assertGreaterEqual(int(payload["error_count"]), 1)
            self.assertTrue(
                any(
                    "unknown_type_fail.sysml" in str(issue.get("path", ""))
                    for issue in payload.get("issues", [])
                    if isinstance(issue, dict)
                )
            )


if __name__ == "__main__":
    unittest.main()
