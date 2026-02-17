#!/usr/bin/env python3
"""SysML v2 validator wrapper with official-first execution.

By default, this CLI delegates to an official `validate-sysml` command
(from official Pilot tooling integration) when available. It also provides
a dependency-free lightweight engine for lexical/import checks, inline code
validation, and fallback workflows.
"""

from __future__ import annotations

import argparse
import bisect
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

MODEL_EXTENSIONS = {".sysml", ".kerml"}

PACKAGE_PATTERN = re.compile(
    r"\b(?:(?:standard\s+)?library\s+)?package\s+(?P<name>'(?:\\.|[^'\\])*'|[A-Za-z_][A-Za-z0-9_]*)",
    flags=re.IGNORECASE,
)
NAMESPACE_PATTERN = re.compile(
    r"\bnamespace\s+(?P<name>'(?:\\.|[^'\\])*'|[A-Za-z_][A-Za-z0-9_]*)",
    flags=re.IGNORECASE,
)
IMPORT_KEYWORD_PATTERN = re.compile(r"\b(?:(public|private|protected)\s+)?import\b", flags=re.IGNORECASE)


@dataclass(order=True)
class ValidationIssue:
    path: str
    line: int
    column: int
    severity: str
    message: str
    code: str = field(compare=False, default="")

    def to_text(self) -> str:
        code_suffix = f" [{self.code}]" if self.code else ""
        return f"{self.path}:{self.line}:{self.column}: {self.severity}: {self.message}{code_suffix}"

    def to_dict(self) -> dict[str, str | int]:
        return {
            "path": self.path,
            "line": self.line,
            "column": self.column,
            "severity": self.severity,
            "message": self.message,
            "code": self.code,
        }


@dataclass
class ImportRef:
    raw_target: str
    normalized_target: str
    visibility: str | None
    line: int
    column: int
    terminator: str


@dataclass
class ParsedModel:
    path: Path
    text: str
    cleaned_text: str
    line_offsets: list[int]
    declared_packages: set[str]
    imports: list[ImportRef]
    lexical_issues: list[ValidationIssue]


@dataclass
class ValidationConfig:
    extra_roots: list[Path]
    include_builtin_library: bool = True
    strict_imports: bool = False
    follow_imports: bool = True


@dataclass
class ValidationResult:
    validated_files: list[str]
    indexed_files: list[str]
    issues: list[ValidationIssue]
    resolved_imports: int
    unresolved_imports: int

    @property
    def error_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity == "warning")

    @property
    def exit_code(self) -> int:
        return 1 if self.error_count else 0


@dataclass
class ResolutionContext:
    project_package_to_files: dict[str, set[Path]]
    library_packages: set[str]
    stem_to_files: dict[str, set[Path]]
    search_roots: list[Path]


def decode_single_quoted_name(token: str) -> str:
    if len(token) < 2 or token[0] != "'" or token[-1] != "'":
        return token
    body = token[1:-1]
    return re.sub(r"\\([ntrvf'\\\"])", lambda m: {
        "n": "\n",
        "t": "\t",
        "r": "\r",
        "v": "\v",
        "f": "\f",
        "'": "'",
        '"': '"',
        "\\": "\\",
    }.get(m.group(1), m.group(1)), body)


def build_line_offsets(text: str) -> list[int]:
    offsets = [0]
    for idx, char in enumerate(text):
        if char == "\n":
            offsets.append(idx + 1)
    return offsets


def index_to_line_col(offsets: list[int], index: int) -> tuple[int, int]:
    line_idx = bisect.bisect_right(offsets, index) - 1
    line_start = offsets[line_idx]
    return line_idx + 1, (index - line_start) + 1


def make_issue(path: Path, offsets: list[int], index: int, severity: str, message: str, code: str) -> ValidationIssue:
    line, column = index_to_line_col(offsets, max(0, index))
    return ValidationIssue(path=str(path), line=line, column=column, severity=severity, message=message, code=code)


def scan_and_clean(path: Path, text: str) -> tuple[str, list[ValidationIssue]]:
    """Remove comments/string-like tokens while preserving line structure.

    The resulting cleaned text keeps original length for stable offset mapping.
    """
    offsets = build_line_offsets(text)
    issues: list[ValidationIssue] = []
    cleaned: list[str] = []

    stack: list[tuple[str, int]] = []
    i = 0
    state = "normal"  # normal | line_comment | block_comment | string
    string_quote = ""
    string_start = 0
    comment_start = 0

    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""

        if state == "normal":
            if ch == "/" and nxt == "/":
                state = "line_comment"
                cleaned.append(" ")
                cleaned.append(" ")
                i += 2
                continue
            if ch == "/" and nxt == "*":
                state = "block_comment"
                comment_start = i
                cleaned.append(" ")
                cleaned.append(" ")
                i += 2
                continue
            if ch in {"\"", "'"}:
                state = "string"
                string_quote = ch
                string_start = i
                cleaned.append(" ")
                i += 1
                continue

            if ch in "([{":
                stack.append((ch, i))
            elif ch in ")]}":
                expected_open = {")": "(", "]": "[", "}": "{"}[ch]
                if not stack or stack[-1][0] != expected_open:
                    issues.append(
                        make_issue(
                            path,
                            offsets,
                            i,
                            "error",
                            f"Unmatched closing delimiter '{ch}'",
                            "UNMATCHED_CLOSING_DELIMITER",
                        )
                    )
                else:
                    stack.pop()

            cleaned.append(ch)
            i += 1
            continue

        if state == "line_comment":
            if ch == "\n":
                state = "normal"
                cleaned.append("\n")
            else:
                cleaned.append(" ")
            i += 1
            continue

        if state == "block_comment":
            if ch == "*" and nxt == "/":
                cleaned.append(" ")
                cleaned.append(" ")
                i += 2
                state = "normal"
                continue
            cleaned.append("\n" if ch == "\n" else " ")
            i += 1
            continue

        # state == string
        if ch == "\\" and i + 1 < len(text):
            cleaned.append(" ")
            cleaned.append(" ")
            i += 2
            continue
        if ch == string_quote:
            cleaned.append(" ")
            i += 1
            state = "normal"
            continue
        if ch == "\n":
            issues.append(
                make_issue(
                    path,
                    offsets,
                    string_start,
                    "error",
                    f"Unterminated quoted token starting with {string_quote}",
                    "UNTERMINATED_QUOTED_TOKEN",
                )
            )
            cleaned.append("\n")
            i += 1
            state = "normal"
            continue

        cleaned.append(" ")
        i += 1

    if state == "block_comment":
        issues.append(
            make_issue(
                path,
                offsets,
                comment_start,
                "error",
                "Unterminated block comment",
                "UNTERMINATED_BLOCK_COMMENT",
            )
        )

    if state == "string":
        issues.append(
            make_issue(
                path,
                offsets,
                string_start,
                "error",
                f"Unterminated quoted token starting with {string_quote}",
                "UNTERMINATED_QUOTED_TOKEN",
            )
        )

    for opening, index in reversed(stack):
        issues.append(
            make_issue(
                path,
                offsets,
                index,
                "error",
                f"Unclosed opening delimiter '{opening}'",
                "UNCLOSED_OPENING_DELIMITER",
            )
        )

    return "".join(cleaned), issues


def parse_declared_packages(cleaned_text: str) -> set[str]:
    packages: set[str] = set()
    for pattern in (PACKAGE_PATTERN, NAMESPACE_PATTERN):
        for match in pattern.finditer(cleaned_text):
            raw = match.group("name")
            name = decode_single_quoted_name(raw)
            if name:
                packages.add(name)
    return packages


def skip_whitespace(text: str, index: int) -> int:
    while index < len(text) and text[index].isspace():
        index += 1
    return index


def extract_imports(path: Path, cleaned_text: str, original_text: str, line_offsets: list[int]) -> list[ImportRef]:
    imports: list[ImportRef] = []

    for match in IMPORT_KEYWORD_PATTERN.finditer(cleaned_text):
        visibility = match.group(1).lower() if match.group(1) else None
        idx = match.end()
        idx = skip_whitespace(original_text, idx)

        if original_text[idx : idx + 3].lower() == "all" and (idx + 3 == len(original_text) or original_text[idx + 3].isspace()):
            idx += 3
            idx = skip_whitespace(original_text, idx)

        start = idx
        while idx < len(cleaned_text) and cleaned_text[idx] not in ";{":
            idx += 1

        terminator = cleaned_text[idx] if idx < len(cleaned_text) else ""
        raw_target = original_text[start:idx].strip()

        if not raw_target:
            continue

        normalized = normalize_import_target(raw_target)
        line, column = index_to_line_col(line_offsets, match.start())

        imports.append(
            ImportRef(
                raw_target=raw_target,
                normalized_target=normalized,
                visibility=visibility,
                line=line,
                column=column,
                terminator=terminator,
            )
        )

    return imports


def normalize_import_target(raw_target: str) -> str:
    target = re.sub(r"\s+", "", raw_target)
    if target.endswith("::**"):
        target = target[:-4]
    if target.endswith("::*"):
        target = target[:-3]
    return target


def load_model(path: Path) -> ParsedModel:
    text = path.read_text(encoding="utf-8")
    line_offsets = build_line_offsets(text)
    cleaned_text, lexical_issues = scan_and_clean(path, text)
    declared_packages = parse_declared_packages(cleaned_text)
    imports = extract_imports(path, cleaned_text, text, line_offsets)
    return ParsedModel(
        path=path,
        text=text,
        cleaned_text=cleaned_text,
        line_offsets=line_offsets,
        declared_packages=declared_packages,
        imports=imports,
        lexical_issues=lexical_issues,
    )


def collect_model_files(paths: Iterable[Path]) -> list[Path]:
    files: set[Path] = set()
    for path in paths:
        if not path.exists():
            continue
        if path.is_file() and path.suffix.lower() in MODEL_EXTENSIONS:
            files.add(path.resolve())
        elif path.is_dir():
            for item in path.rglob("*"):
                if item.is_file() and item.suffix.lower() in MODEL_EXTENSIONS:
                    files.add(item.resolve())
    return sorted(files)


def bundled_library_root() -> Path:
    return Path(__file__).resolve().parent.parent / "assets" / "sysml-library" / "sysml.library"


def bundled_library_index_file() -> Path:
    return Path(__file__).resolve().parent.parent / "assets" / "sysml-library" / "package-index.json"


def load_bundled_library_packages() -> set[str]:
    index_file = bundled_library_index_file()
    if index_file.exists():
        try:
            data = json.loads(index_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return {item for item in data if isinstance(item, str) and item}
        except json.JSONDecodeError:
            pass

    library_root = bundled_library_root()
    if not library_root.exists():
        return set()

    packages: set[str] = set()
    for library_file in collect_model_files([library_root]):
        try:
            packages.update(load_model(library_file).declared_packages)
        except UnicodeDecodeError:
            continue
    return packages


def build_resolution_context(
    parsed_models: dict[Path, ParsedModel],
    library_packages: set[str],
    roots: list[Path],
) -> ResolutionContext:
    project_package_to_files: dict[str, set[Path]] = {}
    for path, model in parsed_models.items():
        for package in model.declared_packages:
            project_package_to_files.setdefault(package, set()).add(path)

    stem_to_files: dict[str, set[Path]] = {}
    for path in parsed_models:
        stem_to_files.setdefault(path.stem, set()).add(path)

    return ResolutionContext(
        project_package_to_files=project_package_to_files,
        library_packages=library_packages,
        stem_to_files=stem_to_files,
        search_roots=roots,
    )


def is_probable_path_import(target: str) -> bool:
    stripped = target.strip()
    if not stripped:
        return False

    if stripped[0] in {"'", '"'} and stripped[-1] == stripped[0]:
        inner = decode_single_quoted_name(stripped) if stripped[0] == "'" else stripped[1:-1]
        return any(sym in inner for sym in ("/", "\\")) or inner.endswith((".sysml", ".kerml"))

    return "/" in stripped or "\\" in stripped or stripped.endswith((".sysml", ".kerml"))


def strip_outer_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        if value[0] == "'":
            return decode_single_quoted_name(value)
        return value[1:-1]
    return value


def resolve_path_import(raw_target: str, source_file: Path, roots: list[Path]) -> Path | None:
    target = strip_outer_quotes(raw_target)
    if not target:
        return None

    probe_values = [target]
    if "::" in target:
        probe_values.append(target.replace("::", "/"))

    candidates: list[Path] = []
    for probe in probe_values:
        probe_path = Path(probe)
        bases: list[Path]
        if probe_path.is_absolute():
            bases = [Path("/")]
        else:
            bases = [source_file.parent, *roots]

        for base in bases:
            candidate = probe_path if probe_path.is_absolute() else (base / probe_path)
            if candidate.suffix.lower() in MODEL_EXTENSIONS:
                candidates.append(candidate)
            else:
                candidates.append(candidate.with_suffix(".sysml"))
                candidates.append(candidate.with_suffix(".kerml"))

    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate.resolve()
    return None


def first_qualified_segment(target: str) -> str:
    if not target:
        return ""

    target = target.strip()
    if target.startswith("'"):
        escaped = False
        for idx in range(1, len(target)):
            ch = target[idx]
            if escaped:
                escaped = False
                continue
            if ch == "\\":
                escaped = True
                continue
            if ch == "'":
                token = target[: idx + 1]
                return decode_single_quoted_name(token)
        return decode_single_quoted_name(target)

    return target.split("::", 1)[0]


def resolve_qualified_import(target: str, context: ResolutionContext) -> tuple[bool, set[Path], str]:
    segment = first_qualified_segment(target)
    if not segment:
        return False, set(), "Import target is empty"

    if segment in context.project_package_to_files:
        return True, set(context.project_package_to_files[segment]), "resolved project package"

    if segment in context.library_packages:
        return True, set(), "resolved bundled library package"

    if segment in context.stem_to_files:
        return True, set(context.stem_to_files[segment]), "resolved by file stem"

    return False, set(), f"No package or file named '{segment}'"


def severity_for_unresolved_import(import_ref: ImportRef, strict_imports: bool) -> str:
    if is_probable_path_import(import_ref.raw_target):
        return "error"
    return "error" if strict_imports else "warning"


def validate_paths(input_paths: list[Path], config: ValidationConfig) -> ValidationResult:
    existing_inputs = [path.resolve() for path in input_paths if path.exists()]
    explicit_directories = [path for path in existing_inputs if path.is_dir()]

    target_files = collect_model_files(existing_inputs)

    issues: list[ValidationIssue] = []
    if not target_files:
        issues.append(
            ValidationIssue(
                path="<input>",
                line=1,
                column=1,
                severity="error",
                message="No .sysml/.kerml files found from the supplied paths",
                code="NO_MODEL_FILES",
            )
        )
        return ValidationResult(
            validated_files=[],
            indexed_files=[],
            issues=issues,
            resolved_imports=0,
            unresolved_imports=0,
        )

    roots: list[Path] = []
    seen_roots: set[Path] = set()

    for directory in explicit_directories:
        if directory not in seen_roots:
            roots.append(directory)
            seen_roots.add(directory)

    for model_file in target_files:
        parent = model_file.parent
        if parent not in seen_roots:
            roots.append(parent)
            seen_roots.add(parent)

    for extra in config.extra_roots:
        if extra.exists() and extra.is_dir():
            resolved = extra.resolve()
            if resolved not in seen_roots:
                roots.append(resolved)
                seen_roots.add(resolved)

    indexed_files = collect_model_files(roots)
    parsed_models: dict[Path, ParsedModel] = {}
    for model_path in indexed_files:
        try:
            parsed_models[model_path] = load_model(model_path)
        except UnicodeDecodeError:
            issues.append(
                ValidationIssue(
                    path=str(model_path),
                    line=1,
                    column=1,
                    severity="error",
                    message="File is not valid UTF-8",
                    code="INVALID_ENCODING",
                )
            )

    library_packages: set[str] = set()
    if config.include_builtin_library:
        library_packages = load_bundled_library_packages()

    context = build_resolution_context(parsed_models, library_packages, roots)

    validate_set: set[Path] = set(target_files)
    if explicit_directories:
        # When a directory is provided, validate everything under it.
        validate_set = set(collect_model_files(explicit_directories))

    if config.follow_imports and not explicit_directories:
        queue = list(validate_set)
        seen = set(validate_set)
        while queue:
            current = queue.pop(0)
            model = parsed_models.get(current)
            if not model:
                continue

            for import_ref in model.imports:
                if is_probable_path_import(import_ref.raw_target):
                    resolved_path = resolve_path_import(import_ref.raw_target, current, context.search_roots)
                    if resolved_path and resolved_path in parsed_models and resolved_path not in seen:
                        seen.add(resolved_path)
                        queue.append(resolved_path)
                else:
                    resolved, resolved_files, _ = resolve_qualified_import(import_ref.normalized_target, context)
                    if resolved:
                        for resolved_file in resolved_files:
                            if resolved_file not in seen:
                                seen.add(resolved_file)
                                queue.append(resolved_file)

        validate_set = seen

    resolved_imports = 0
    unresolved_imports = 0

    for model_path in sorted(validate_set):
        model = parsed_models.get(model_path)
        if not model:
            continue

        issues.extend(model.lexical_issues)

        for import_ref in model.imports:
            if not import_ref.terminator:
                issues.append(
                    ValidationIssue(
                        path=str(model_path),
                        line=import_ref.line,
                        column=import_ref.column,
                        severity="error",
                        message="Import statement is missing ';' or '{' terminator",
                        code="MALFORMED_IMPORT",
                    )
                )
                unresolved_imports += 1
                continue

            if is_probable_path_import(import_ref.raw_target):
                resolved_path = resolve_path_import(import_ref.raw_target, model_path, context.search_roots)
                if resolved_path:
                    resolved_imports += 1
                else:
                    unresolved_imports += 1
                    issues.append(
                        ValidationIssue(
                            path=str(model_path),
                            line=import_ref.line,
                            column=import_ref.column,
                            severity="error",
                            message=f"Cannot resolve import path '{import_ref.raw_target}'",
                            code="UNRESOLVED_IMPORT_PATH",
                        )
                    )
                continue

            resolved, _, reason = resolve_qualified_import(import_ref.normalized_target, context)
            if resolved:
                resolved_imports += 1
            else:
                unresolved_imports += 1
                severity = severity_for_unresolved_import(import_ref, config.strict_imports)
                issues.append(
                    ValidationIssue(
                        path=str(model_path),
                        line=import_ref.line,
                        column=import_ref.column,
                        severity=severity,
                        message=f"Cannot resolve import '{import_ref.raw_target}'. {reason}.",
                        code="UNRESOLVED_QUALIFIED_IMPORT",
                    )
                )

    issues.sort()

    return ValidationResult(
        validated_files=[str(path) for path in sorted(validate_set)],
        indexed_files=[str(path) for path in sorted(parsed_models.keys())],
        issues=issues,
        resolved_imports=resolved_imports,
        unresolved_imports=unresolved_imports,
    )


def build_summary_line(result: ValidationResult) -> str:
    return (
        f"Validated {len(result.validated_files)} file(s); "
        f"{result.error_count} error(s), {result.warning_count} warning(s), "
        f"{result.resolved_imports} import(s) resolved, {result.unresolved_imports} unresolved."
    )


def print_text_report(result: ValidationResult, include_issues: bool = True) -> None:
    if include_issues:
        for issue in result.issues:
            print(issue.to_text(), file=sys.stderr if issue.severity == "error" else sys.stdout)

    summary = build_summary_line(result)
    stream = sys.stderr if result.error_count else sys.stdout
    print(summary, file=stream)


def print_json_report(result: ValidationResult) -> None:
    payload = {
        "validated_files": result.validated_files,
        "indexed_files": result.indexed_files,
        "error_count": result.error_count,
        "warning_count": result.warning_count,
        "resolved_imports": result.resolved_imports,
        "unresolved_imports": result.unresolved_imports,
        "issues": [issue.to_dict() for issue in result.issues],
        "exit_code": result.exit_code,
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def extract_first_fenced_code_block(text: str) -> str | None:
    match = re.search(r"```(?:[^\n`]*)\n([\s\S]*?)```", text)
    if not match:
        return None
    return match.group(1).strip() + "\n"


def parse_official_validator_output(raw_output: str) -> tuple[list[ValidationIssue], list[str]]:
    issues: list[ValidationIssue] = []
    passthrough_lines: list[str] = []
    pattern = re.compile(r"^(?P<path>.+?):(?P<line>\d+):(?P<column>\d+):\s*(?P<severity>\w+):\s*(?P<message>.*)$")

    for line in raw_output.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        m = pattern.match(stripped)
        if not m:
            passthrough_lines.append(stripped)
            continue

        severity = m.group("severity").lower()
        if severity not in {"error", "warning"}:
            severity = "warning"

        issues.append(
            ValidationIssue(
                path=m.group("path"),
                line=int(m.group("line")),
                column=int(m.group("column")),
                severity=severity,
                message=m.group("message"),
                code="OFFICIAL_VALIDATOR",
            )
        )

    return issues, passthrough_lines


def discover_official_validator_command(override: str | None) -> list[str] | None:
    if override:
        return shlex.split(override)

    env_cmd = os.getenv("SYSML_V2_VALIDATE_CMD", "").strip()
    if env_cmd:
        return shlex.split(env_cmd)

    skill_root = Path(__file__).resolve().parent.parent
    local_candidates = [
        skill_root / "assets" / "official-validator" / "validate-sysml",
        skill_root / "scripts" / "official-validator" / "validate-sysml",
    ]
    for candidate in local_candidates:
        if candidate.exists() and os.access(candidate, os.X_OK):
            return [str(candidate)]

    global_cmd = shutil.which("validate-sysml")
    if global_cmd:
        return [global_cmd]

    return None


def run_official_validation(input_paths: list[Path], official_cmd: list[str]) -> tuple[ValidationResult, str, int]:
    command = [*official_cmd, *[str(path) for path in input_paths]]
    proc = subprocess.run(command, capture_output=True, text=True)

    chunks = []
    if proc.stdout:
        chunks.append(proc.stdout.strip())
    if proc.stderr:
        chunks.append(proc.stderr.strip())
    raw_output = "\n".join(chunk for chunk in chunks if chunk)

    issues, passthrough = parse_official_validator_output(raw_output)
    if proc.returncode != 0 and not issues:
        message = passthrough[-1] if passthrough else "Official SysML validator returned a non-zero exit code"
        issues.append(
            ValidationIssue(
                path="<official-validator>",
                line=1,
                column=1,
                severity="error",
                message=message,
                code="OFFICIAL_VALIDATOR_FAILED",
            )
        )

    indexed = collect_model_files(input_paths)
    if not indexed:
        indexed = [path.resolve() for path in input_paths if path.exists()]

    result = ValidationResult(
        validated_files=[str(path) for path in indexed],
        indexed_files=[str(path) for path in indexed],
        issues=sorted(issues),
        resolved_imports=0,
        unresolved_imports=0,
    )
    return result, raw_output, proc.returncode


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate SysML v2 files/directories with official or lightweight checks.",
    )
    parser.add_argument("paths", nargs="*", help="SysML/KerML files or directories to validate")
    parser.add_argument(
        "--root",
        action="append",
        default=[],
        help="Additional project root directory for import resolution (lightweight engine)",
    )
    parser.add_argument(
        "--no-builtin-library",
        action="store_true",
        help="Disable bundled SysML v2 library package index (lightweight engine)",
    )
    parser.add_argument(
        "--strict-imports",
        action="store_true",
        help="Treat unresolved qualified imports as errors instead of warnings (lightweight engine)",
    )
    parser.add_argument(
        "--no-follow-imports",
        action="store_true",
        help="When validating specific files, do not include transitively referenced project files (lightweight engine)",
    )
    parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="Output format",
    )
    parser.add_argument(
        "--engine",
        choices=["official", "lightweight", "auto"],
        default="official",
        help="Validation engine: official (default), lightweight, or auto",
    )
    parser.add_argument(
        "--official-command",
        help="Override official validator command, e.g. '/path/to/validate-sysml'",
    )
    inline_group = parser.add_mutually_exclusive_group()
    inline_group.add_argument(
        "--stdin",
        action="store_true",
        help="Read one SysML/KerML snippet from stdin and validate it",
    )
    inline_group.add_argument(
        "--text",
        help="Validate SysML/KerML code provided as inline text",
    )
    parser.add_argument(
        "--extract-fenced",
        action="store_true",
        help="When using --stdin/--text, extract the first fenced Markdown code block",
    )
    parser.add_argument(
        "--virtual-path",
        default="snippet.sysml",
        help="Virtual file path used for --stdin/--text input (default: snippet.sysml)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    input_paths = [Path(item) for item in args.paths]
    inline_text: str | None = None

    if args.stdin:
        inline_text = sys.stdin.read()
    elif args.text is not None:
        inline_text = args.text

    temp_dir: tempfile.TemporaryDirectory[str] | None = None
    if inline_text is not None:
        if args.extract_fenced:
            extracted = extract_first_fenced_code_block(inline_text)
            if extracted is None:
                print("Error: No fenced Markdown code block found in inline input.", file=sys.stderr)
                return 2
            inline_text = extracted

        temp_dir = tempfile.TemporaryDirectory(prefix="sysmlv2-inline-")
        virtual_path = Path(args.virtual_path)
        if virtual_path.is_absolute():
            virtual_path = Path(*virtual_path.parts[1:]) if len(virtual_path.parts) > 1 else Path("snippet.sysml")
        if str(virtual_path).strip() == "":
            virtual_path = Path("snippet.sysml")
        virtual_file = Path(temp_dir.name) / virtual_path
        virtual_file.parent.mkdir(parents=True, exist_ok=True)
        virtual_file.write_text(inline_text, encoding="utf-8")
        input_paths.insert(0, virtual_file)

    if not input_paths:
        print("Error: Provide at least one path, --stdin, or --text.", file=sys.stderr)
        return 2

    selected_engine = args.engine
    if selected_engine == "auto":
        selected_engine = "official" if discover_official_validator_command(args.official_command) else "lightweight"

    try:
        if selected_engine == "official":
            official_cmd = discover_official_validator_command(args.official_command)
            if not official_cmd:
                print("Error: Official SysML validator command not found.", file=sys.stderr)
                print(
                    "Install or refresh official runtime and ensure `validate-sysml` is executable, "
                    "or set SYSML_V2_VALIDATE_CMD / --official-command.",
                    file=sys.stderr,
                )
                print(
                    "You can bootstrap via: scripts/setup_official_validator.sh (self-contained mode can bootstrap Java/Maven).",
                    file=sys.stderr,
                )
                return 2

            result, raw_output, exit_code = run_official_validation(input_paths, official_cmd)

            if args.format == "json":
                print_json_report(result)
            else:
                if raw_output:
                    stream = sys.stderr if exit_code != 0 else sys.stdout
                    print(raw_output, file=stream)
                print_text_report(result, include_issues=False)
            return exit_code if exit_code in (0, 1) else result.exit_code

        config = ValidationConfig(
            extra_roots=[Path(item).resolve() for item in args.root],
            include_builtin_library=not args.no_builtin_library,
            strict_imports=args.strict_imports,
            follow_imports=not args.no_follow_imports,
        )
        result = validate_paths(input_paths, config)

        if args.format == "json":
            print_json_report(result)
        else:
            print_text_report(result)

        return result.exit_code
    finally:
        if temp_dir is not None:
            temp_dir.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
