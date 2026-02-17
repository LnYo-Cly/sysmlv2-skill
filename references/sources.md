# Sources and Upstream References

Checked on 2026-02-16.

## Primary Repositories

- Skill default validator source (pinned):
  - https://github.com/LnYo-Cly/sysmlv2-validator
  - pinned default revision in refresh script: `1138118afd771d566723c4cd5706a686a6b027fc`
- Upstream reference validator implementation (inspiration):
  - https://github.com/DeciSym/sysmlv2-validator
- SysML v2 release artifacts and libraries:
  - https://github.com/Systems-Modeling/SysML-v2-Release
- SysML v2 pilot implementation:
  - https://github.com/Systems-Modeling/SysML-v2-Pilot-Implementation

## Official Specifications and Grammar Resources

- OMG SysML v2 standard page:
  - https://www.omg.org/spec/SysML
- SysML v2 textual notation grammar (`SysML-textual-bnf.kebnf`) in release repo:
  - https://github.com/Systems-Modeling/SysML-v2-Release/tree/master/bnf
- KerML textual grammar (`KerML-textual-bnf.kebnf`) in release repo:
  - https://github.com/Systems-Modeling/SysML-v2-Release/tree/master/bnf

## Practical Documentation

- SysML v2 release README:
  - https://github.com/Systems-Modeling/SysML-v2-Release/blob/master/README.md
- SysML v2 pilot implementation README:
  - https://github.com/Systems-Modeling/SysML-v2-Pilot-Implementation/blob/master/README.adoc

## Notes for Skill Maintainers

- Bundled standard library content in this skill comes from `SysML-v2-Release/sysml.library`.
- If upstream grammar or library changes, refresh `assets/sysml-library/` and run:
  - `python3 scripts/rebuild_library_index.py`
