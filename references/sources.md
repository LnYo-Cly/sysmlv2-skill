# Sources and Upstream References

Checked on 2026-02-17.

## How to Use This File

Each source below includes:

- Purpose: why this source matters.
- Start paths: exact entry points (not only repo root).
- Use in this skill: where to apply it (syntax, examples, validator behavior, maintenance).

## 1) Skill Default Validator Source

- URL:
  - https://github.com/LnYo-Cly/sysmlv2-validator
- Purpose:
  - Default runtime source used by `scripts/setup_official_validator.sh`.
- Start paths:
  - `README.md`
  - `validate-sysml`
  - `scripts/build.sh`
  - `src/`
- Use in this skill:
  - Runtime refresh behavior, wrapper expectations, and validator execution semantics.

## 2) Upstream Reference Validator (Inspiration)

- URL:
  - https://github.com/DeciSym/sysmlv2-validator
- Purpose:
  - Architectural and implementation reference for official-validator integration style.
- Start paths:
  - `README.md`
  - `validate-sysml`
  - `src/`
- Use in this skill:
  - Cross-checking implementation ideas and migration options.

## 3) SysML v2 Release Artifacts and Libraries

- URL:
  - https://github.com/Systems-Modeling/SysML-v2-Release
- Purpose:
  - Canonical grammar artifacts, examples, and library assets.
- Start paths:
  - `bnf/SysML-textual-bnf.kebnf`
  - `bnf/KerML-textual-bnf.kebnf`
  - `sysml/src/examples/`
  - `sysml.library/`
- Use in this skill:
  - Syntax reference grounding, example curation, and bundled library maintenance.

## 4) SysML v2 Pilot Implementation

- URL:
  - https://github.com/Systems-Modeling/SysML-v2-Pilot-Implementation
- Purpose:
  - Official Pilot toolchain context and runtime behavior reference.
- Start paths:
  - `README.adoc`
  - `sysml.library/`
  - `org.omg.sysml.xtext/`
  - `org.omg.kerml.xtext/`
- Use in this skill:
  - Interpreting official diagnostics and aligning validation expectations.

## 5) OMG Specification Entry Points

- URL:
  - https://www.omg.org/spec/SysML
- Purpose:
  - Standards authority reference.
- Start paths:
  - SysML v2 specification entry page
- Use in this skill:
  - Normative language for conformance discussions.

## 6) Practical Documentation

- SysML v2 Release README:
  - https://github.com/Systems-Modeling/SysML-v2-Release/blob/master/README.md
- SysML v2 Pilot README:
  - https://github.com/Systems-Modeling/SysML-v2-Pilot-Implementation/blob/master/README.adoc
- Use in this skill:
  - Installation context, repository orientation, and update checks.

## Maintenance Notes

- Bundled standard-library content in this skill comes from `SysML-v2-Release/sysml.library`.
- When grammar/library sources evolve:
  1. Refresh runtime if needed: `bash scripts/setup_official_validator.sh`
  2. Refresh package index: `python3 scripts/rebuild_library_index.py`
  3. Re-run tests and validation before publishing.
