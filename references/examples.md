# SysML v2 Examples

Use these examples as high-precision context when asking the model to generate or refactor SysML v2 code.

## Table of Contents

- A) Minimal single-file model
- B) Multi-file qualified import
- C) Path import across folders
- D) Recursive namespace import
- E) Inline snippet validation
- F) Negative examples and expected failures
- Prompt templates

## A) Minimal Single-file Model

`demo.sysml`

```sysml
package Demo {
    part def Engine;
}
```

Validate:

```bash
python3 scripts/sysmlv2_validate.py demo.sysml
```

## B) Multi-file Qualified Import

`shared/definitions.sysml`

```sysml
package SharedDefs {
    part def Sensor;
    part def Controller;
}
```

`system/vehicle.sysml`

```sysml
package VehicleSystem {
    private import SharedDefs::*;

    part def Vehicle {
        part sensor: Sensor;
        part controller: Controller;
    }
}
```

Validate target file with import resolution:

```bash
python3 scripts/sysmlv2_validate.py system/vehicle.sysml --root .
```

## C) Path Import Across Folders

`defs/common.sysml`

```sysml
package CommonDefs {
    part def Shared;
}
```

`main.sysml`

```sysml
package Main {
    private import "defs/common.sysml";
    part def UsesCommon;
}
```

Validate:

```bash
python3 scripts/sysmlv2_validate.py main.sysml --root .
```

## D) Recursive Namespace Import

`pkg_a.sysml`

```sysml
package PackageA {
    part def X;
}
```

`main_recursive.sysml`

```sysml
package Main {
    private import all PackageA::**;
}
```

Validate:

```bash
python3 scripts/sysmlv2_validate.py main_recursive.sysml --root .
```

## E) Inline Snippet Validation

Useful when the model generated code but no file exists yet.

From stdin:

```bash
echo "package Inline { part def A; }" | python3 scripts/sysmlv2_validate.py --stdin --format json
```

From Markdown fenced block:

~~~bash
cat <<'SNIP' | python3 scripts/sysmlv2_validate.py --stdin --extract-fenced --format json
```sysml
package InlineFenced {
    part def A;
}
```
SNIP
~~~

## F) Negative Examples and Expected Failures

### F1) Missing Closing Brace (syntax error)

`broken_syntax.sysml`

```sysml
package Broken {
    part def Engine;
```

Expected: non-zero exit and syntax error (for example, `<EOF>` expecting `}` from official engine).

### F2) Unknown Type (semantic resolution error)

`unknown_type.sysml`

```sysml
package Broken {
    part x: DoesNotExist;
}
```

Expected: non-zero exit and unresolved/unknown type diagnostics.

### F3) Private Import Visibility Failure

`p2.sysml`

```sysml
package P2 {
    part def A;
}
```

`private_visibility_fail.sysml`

```sysml
package P1 {
    private import P2::*;
}

package P3 {
    part y: A;
    part y1: P2::A;
}
```

Expected: non-zero exit with private visibility diagnostics in official validation.

## Prompt Templates

Generation template:

```text
Use $sysml-v2-guide-validator.
Generate SysML v2 for [domain] with top-level package [name],
imports [list], and definitions [list].
Follow references/syntax-quick-reference.md and keep imports resolvable.
Return code in one fenced sysml block.
```

Refactor template:

```text
Use $sysml-v2-guide-validator.
Refactor this SysML v2 file into a multi-file layout.
Create one primary package per file and keep imports explicit.
Then validate with scripts/sysmlv2_validate.py.
```

Review template:

```text
Use $sysml-v2-guide-validator.
Review this project for syntax issues, unresolved imports,
and package organization problems.
Provide findings first, then a patch sequence.
```
