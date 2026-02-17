# Validation Guide

Use `scripts/sysmlv2_validate.py` as a unified wrapper.
Default engine is `official`, backed by the SysML v2 Pilot-based validator.

## Setup Official Validator

Bundled runtime is available by default (no setup required for normal use).

Optional: refresh bundled runtime from source:

```bash
bash scripts/setup_official_validator.sh
```

Default refresh source is pinned to `https://github.com/LnYo-Cly/sysmlv2-validator` at commit `1138118afd771d566723c4cd5706a686a6b027fc`.
Use custom source repository/revision when refreshing:

```bash
SYSML_V2_VALIDATOR_REPO=https://github.com/LnYo-Cly/sysmlv2-validator \
SYSML_V2_VALIDATOR_REF=1138118afd771d566723c4cd5706a686a6b027fc \
SYSML_V2_VALIDATOR_BACKUP_KEEP=1 \
SYSML_V2_KEEP_BUILD_SRC=0 \
bash scripts/setup_official_validator.sh
```

Optional command override:

```bash
export SYSML_V2_VALIDATE_CMD="/absolute/path/to/validate-sysml"
```

## Quick Commands

Official validation for one file (default):

```bash
python3 scripts/sysmlv2_validate.py path/to/model.sysml
```

Official validation for a directory:

```bash
python3 scripts/sysmlv2_validate.py path/to/project
```

Official validation with JSON output (CI-friendly):

```bash
python3 scripts/sysmlv2_validate.py path/to/project --format json
```

Force lightweight engine:

```bash
python3 scripts/sysmlv2_validate.py path/to/project --engine lightweight --strict-imports
```

Auto-select engine (`official` if available, else `lightweight`):

```bash
python3 scripts/sysmlv2_validate.py path/to/project --engine auto
```

Disable bundled SysML library lookup (lightweight only):

```bash
python3 scripts/sysmlv2_validate.py path/to/model.sysml --engine lightweight --no-builtin-library
```

Validate inline code from stdin:

```bash
echo 'package Demo { part def A; }' | python3 scripts/sysmlv2_validate.py --stdin
```

Validate Markdown response text by extracting first fenced code block:

~~~bash
cat <<'SNIP' | python3 scripts/sysmlv2_validate.py --stdin --extract-fenced
```sysml
package Demo { part def A; }
```
SNIP
~~~

## Engine Semantics

### Official Engine (`--engine official`, default)

- Calls bundled `assets/official-validator/validate-sysml` by default.
- Uses official parsing/validation behavior from the Pilot toolchain.
- Treats upstream diagnostics as source-of-truth.
- Discovers command in this order:
  - `--official-command`
  - `SYSML_V2_VALIDATE_CMD`
  - `assets/official-validator/validate-sysml`
  - `validate-sysml` from `PATH`

### Lightweight Engine (`--engine lightweight`)

- Performs dependency-free lexical and import checks.
- Supports single-file, cross-file, and directory-level validation.
- Supports inline snippet validation via `--stdin` or `--text`.
- Supports Markdown fenced-block extraction via `--extract-fenced`.

## Lightweight Checks

- Unbalanced delimiters: `() [] {}`
- Unterminated block comments and quoted tokens
- Import resolution:
  - qualified imports (`PackageA::*`, `PackageA::Element`)
  - recursive imports (`PackageA::**`)
  - path imports (`"relative/path.sysml"`)
- Directory-level validation for `.sysml` and `.kerml`

## Import Resolution Strategy (Lightweight)

1. Resolve against packages declared in project files.
2. Resolve against file stems in the project.
3. Resolve against bundled `sysml.library` package index.
4. Resolve path imports relative to source file and `--root` folders.

## Severity Rules (Lightweight)

- Path import unresolved: always `error`
- Qualified import unresolved:
  - `warning` by default
  - `error` with `--strict-imports`

## Error Codes

Lightweight codes:

- `NO_MODEL_FILES`
- `INVALID_ENCODING`
- `UNMATCHED_CLOSING_DELIMITER`
- `UNCLOSED_OPENING_DELIMITER`
- `UNTERMINATED_BLOCK_COMMENT`
- `UNTERMINATED_QUOTED_TOKEN`
- `MALFORMED_IMPORT`
- `UNRESOLVED_IMPORT_PATH`
- `UNRESOLVED_QUALIFIED_IMPORT`

Official wrapper codes:

- `OFFICIAL_VALIDATOR` (parsed upstream diagnostic line)
- `OFFICIAL_VALIDATOR_FAILED` (non-zero exit without parseable diagnostic)

## Boundaries

- Prefer `official` engine for conformance-critical decisions.
- Use `lightweight` engine for fast pre-checks, import-hygiene analysis, and offline fallback.
- `lightweight` does not replace official semantic conformance checks.
