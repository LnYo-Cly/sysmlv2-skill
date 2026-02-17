# SysML v2 Examples

Use these examples as high-precision context when asking the model to generate SysML v2 code.

## Example A: Multi-file Project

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

## Example B: Requirement + Allocation Skeleton

```sysml
package MissionModel {
    requirement def Req_Accuracy {
        doc /* Position error shall be below threshold. */
    }

    part def NavigationSubsystem;

    allocation def ReqToNav {
        end requirementEnd: Req_Accuracy;
        end implementationEnd: NavigationSubsystem;
    }
}
```

## Example C: Library Import Usage

```sysml
package UnitsDemo {
    private import ScalarValues::*;
    private import Quantities::*;

    attribute def TemperatureValue;
}
```

## Prompt Templates

Generation prompt template:

```text
Use $sysml-v2-guide-validator.
Generate SysML v2 for [domain] with top-level package [name],
required imports [list], and definitions [list].
Follow references/syntax-quick-reference.md and keep imports resolvable.
```

Refactor prompt template:

```text
Use $sysml-v2-guide-validator.
Refactor this SysML v2 file into a multi-file layout.
Create one primary package per file and keep imports explicit.
Then validate with scripts/sysmlv2_validate.py.
```

Review prompt template:

```text
Use $sysml-v2-guide-validator.
Review this project for syntax issues, unresolved imports,
and package organization problems. Provide a patch plan first.
```
