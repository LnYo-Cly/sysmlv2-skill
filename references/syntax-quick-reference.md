# SysML v2 Syntax Quick Reference

Use this file when generating or fixing textual `.sysml` / `.kerml` content.

## Table of Contents

- 1) Lexical Rules
- 2) File and Package Skeletons
- 3) Import Forms
- 4) Common Definition Patterns
- 5) Multi-file Project Rules
- 6) Common Error Signatures and Fixes
- 7) Generation Checklist
- 8) Boundaries

## 1) Lexical Rules

- Use `//` for single-line comments.
- Use `/* ... */` for block comments and `doc /* ... */` for documentation blocks.
- Use `'name with spaces'` for unrestricted identifiers.
- Use `"string value"` for string literals.
- Keep delimiters balanced: `() [] {}`.
- End import statements with `;`.

## 2) File and Package Skeletons

Minimal package:

```sysml
package VehicleDomain {
    part def Engine;
}
```

Standard-library package form:

```sysml
standard library package MyLibrary {
}
```

Quoted package names (when needed):

```sysml
package 'Vehicle Domain' {
    part def Engine;
}
```

## 3) Import Forms

Qualified package/member imports:

```sysml
private import ScalarValues::*;
public import Systems::*;
private import PackageA::PartX;
```

Recursive namespace import:

```sysml
private import all PackageA::**;
```

Path-style project import (supported by this skill workflow):

```sysml
private import "shared/definitions.sysml";
```

When to choose which:

- Use qualified imports (`Package::*`) when package names are stable and explicit.
- Use path imports when folder layout drives composition across files.
- Use recursive imports sparingly (`all ...::**`) to avoid accidental over-coupling.

## 4) Common Definition Patterns

Part definition and typed parts:

```sysml
part def Wheel;

part def Car {
    part frontLeft: Wheel;
    part frontRight: Wheel;
}
```

Interface and port skeleton:

```sysml
interface def DataInterface;

port def DataPort {
    in item inputData;
    out item outputData;
}
```

Requirement skeleton:

```sysml
requirement def SafetyRequirement {
    doc /* System shall prevent unsafe operation. */
}
```

Attribute skeleton:

```sysml
attribute def TemperatureValue;
```

## 5) Multi-file Project Rules

- Keep one primary package per file.
- Name files to match top-level package names where practical.
- Put shared definitions in `shared/` and feature-specific packages in feature folders.
- Keep imports explicit; avoid relying on ambiguous short names.
- Re-validate after each package-level change.

Recommended validation sequence:

1. Validate touched file(s).
2. Validate the containing folder.
3. Validate the whole project root.

## 6) Common Error Signatures and Fixes

Error signature: `mismatched input '<EOF>' expecting '}'`

- Cause: missing closing brace.
- Fix: close all open blocks and re-run validation.

Error signature: unknown or unresolved type/member

- Cause: missing import or typo in qualified name.
- Fix: add/repair import and confirm referenced package exists.

Error signature: unresolved import path (lightweight)

- Cause: path import target not found from current file/root search paths.
- Fix: correct relative path or include proper `--root`.

Error signature: private import visibility issue (official engine)

- Cause: symbol imported privately but referenced outside that scope.
- Fix: move usage into valid scope or adjust import visibility/model structure.

## 7) Generation Checklist

Before finalizing generated SysML v2:

1. Confirm top-level package names and file layout.
2. Confirm every non-local type has an explicit import path/namespace.
3. Confirm no dangling or wildcard-heavy imports without intent.
4. Run official validation first.
5. Use lightweight mode as a secondary import-hygiene check when needed.

## 8) Boundaries

- Full semantic conformance requires official SysML v2 Pilot-based validation.
- Lightweight validation is useful for fast lexical/import checks, not full conformance.
- If a generated construct is uncertain, prefer an official example pattern and validate.
