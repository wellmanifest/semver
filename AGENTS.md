# AGENTS.md - wellmanifest/semver

Normative standard pack for Semantic Versioning and CI/CD pipelines across embedded microcontrollers (e.g., ESP32 / M5Stack CoreS3) and edge Linux hosts (e.g., Raspberry Pi 5).

## Rules for Agents

1. Standard owner: `wellmanifest/semver`.
2. Fail-closed: Never increment firmware versions without corresponding binary digests (ELF SHA256, app binary SHA256) and validated safe-state preconditions.
3. Keep `policy.json`, `dsl-manifest.json`, and `docs/information/embedded-semver-standard.md` synchronized whenever modifying normative rules.
4. Run `python3 -m unittest discover -s tests -v` and `python3 operations/conformance.py examples/heterogeneous-release-manifest.json` before proposing changes.
5. All operations in `operations/` must remain offline, read-only and free of side effects.
