# SysML v2 Syntax Quick Reference

Use this file when generating or fixing textual `.sysml` / `.kerml` content.

## 1) Lexical Rules

- Use `//` for single-line note comments.
- Use `/* ... */` for block comments and `doc /* ... */` for documentation blocks.
- Use `'name with spaces'` for unrestricted identifiers.
- Use `"string value"` for string literals.
- Keep delimiters balanced: `() [] {}`.

## 2) Packages and Namespaces

Minimal package:

```sysml
package VehicleDomain {
    part def Engine;
}
```

Standard library package form:

```sysml
standard library package MyLibrary {
}
```

## 3) Imports

Typical imports:

```sysml
private import ScalarValues::*;
public import Systems::*;
private import PackageA::PartX;
```

Recursive namespace import:

```sysml
private import all PackageA::**;
```

Path-style project import (tooling extension supported by this skill validator):

```sysml
private import "shared/definitions.sysml";
```

## 4) Common Definition/Usage Patterns

Part definition and usage:

```sysml
part def Wheel;

part def Car {
    part frontLeft: Wheel;
    part frontRight: Wheel;
}
```

Port and interface:

```sysml
interface def DataInterface;

port def DataPort {
    in item inputData;
    out item outputData;
}
```

Requirements:

```sysml
requirement def SafetyRequirement {
    doc /* System shall prevent unsafe operation. */
}
```

## 5) Project Organization Recommendations

- Keep one primary package per file.
- Name files to match top-level package names.
- Place shared domain definitions in `shared/` and import from feature packages.
- Keep imports explicit; avoid ambiguous short names.
- Validate frequently after each package-level edit.

## 6) Known Limits

- Full semantic conformance still requires the official SysML v2 Pilot Implementation.
- This skill's validator focuses on lexical integrity and import resolution for practical project workflows.
