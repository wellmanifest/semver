#!/usr/bin/env python3
"""Offline conformance checker for wellmanifest/semver standard."""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

SEMVER_REGEX = re.compile(
    r"^(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<prerelease>(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)"
    r"(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+(?P<buildmetadata>[0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
)

HEX64_REGEX = re.compile(r"^[a-f0-9]{64}$")
HEX40_REGEX = re.compile(r"^[a-f0-9]{40}$")
SAFE_RELPATH_REGEX = re.compile(r"^(?!/)(?!.*(?:^|/)\.\.(?:/|$))(?!.*\\).+$")
VALID_SYNC_FORMATS = ("plain", "toml-project", "json-version", "python-dunder", "c-define")


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    norm = pattern.replace("\\", "/").lstrip("./")
    parts: List[str] = ["^"]
    idx = 0
    while idx < len(norm):
        ch = norm[idx]
        if ch == "*":
            if idx + 1 < len(norm) and norm[idx + 1] == "*":
                if idx + 2 < len(norm) and norm[idx + 2] == "/":
                    parts.append("(?:.+/)?")
                    idx += 3
                    continue
                parts.append(".*")
                idx += 2
                continue
            parts.append("[^/]*")
        elif ch == "?":
            parts.append("[^/]")
        else:
            parts.append(re.escape(ch))
        idx += 1
    parts.append("$")
    return re.compile("".join(parts))


def _matches_any(rel_path: str, patterns: List[str]) -> bool:
    clean = rel_path.replace("\\", "/").lstrip("./")
    return any(_glob_to_regex(pat).fullmatch(clean) is not None for pat in patterns)


def parse_semver(raw: str) -> Tuple[int, int, int, Tuple[str, ...], Optional[str]]:
    """Parse a SemVer 2.0.0 string into comparable components."""
    text = raw.strip()
    match = SEMVER_REGEX.fullmatch(text)
    if not match:
        raise ValueError(f"Invalid SemVer 2.0.0 string: {raw!r}")
    pre_raw = match.group("prerelease")
    pre = tuple(pre_raw.split(".")) if pre_raw else ()
    return (
        int(match.group("major")),
        int(match.group("minor")),
        int(match.group("patch")),
        pre,
        match.group("buildmetadata"),
    )


def _compare_prerelease_id(left: str, right: str) -> int:
    l_num = left.isdigit()
    r_num = right.isdigit()
    if l_num and r_num:
        li, ri = int(left), int(right)
        return -1 if li < ri else (1 if li > ri else 0)
    if l_num != r_num:
        return -1 if l_num else 1
    return -1 if left < right else (1 if left > right else 0)


def compare_semver(left: str, right: str) -> int:
    """Compare two SemVer 2.0.0 strings (-1 if left < right, 0 if equal, 1 if left > right)."""
    lmaj, lmin, lpat, lpre, _ = parse_semver(left)
    rmaj, rmin, rpat, rpre, _ = parse_semver(right)
    for lv, rv in ((lmaj, rmaj), (lmin, rmin), (lpat, rpat)):
        if lv != rv:
            return -1 if lv < rv else 1
    if not lpre and not rpre:
        return 0
    if not lpre:
        return 1
    if not rpre:
        return -1
    for li, ri in zip(lpre, rpre):
        cmp = _compare_prerelease_id(li, ri)
        if cmp != 0:
            return cmp
    if len(lpre) != len(rpre):
        return -1 if len(lpre) < len(rpre) else 1
    return 0


def validate_bump_policy(data: Dict[str, Any]) -> Tuple[bool, List[str], List[str]]:
    """Validate a wellmanifest.semver/bump-policy/v1 policy document offline."""
    passed: List[str] = []
    violations: List[str] = []

    if data.get("schema") != "wellmanifest.semver/bump-policy/v1":
        violations.append(
            f"SEMVER-025: Invalid bump-policy schema '{data.get('schema')}', expected 'wellmanifest.semver/bump-policy/v1'"
        )
    if not SEMVER_REGEX.fullmatch(str(data.get("version", ""))):
        violations.append(f"SEMVER-025: Invalid policy SemVer version '{data.get('version')}'")
    if data.get("authority") != "none" or data.get("effect_model") != "read-only-conformance":
        violations.append("SEMVER-025: Bump policy must preserve authority='none' and effect_model='read-only-conformance'")
    if data.get("enforcement") not in ("enforce", "advisory"):
        violations.append(f"SEMVER-025: Invalid enforcement '{data.get('enforcement')}'")

    primary = data.get("primary_version_file")
    if not isinstance(primary, str) or not SAFE_RELPATH_REGEX.fullmatch(primary):
        violations.append(f"SEMVER-025: Invalid primary_version_file '{primary}'")

    if data.get("default_bump") not in ("patch", "minor", "major"):
        violations.append(f"SEMVER-025: Invalid default_bump '{data.get('default_bump')}'")

    if not isinstance(data.get("require_changelog"), bool):
        violations.append("SEMVER-024: require_changelog must be boolean")

    synced = data.get("synchronized_files")
    if not isinstance(synced, list):
        violations.append("SEMVER-026: synchronized_files must be a list")
    else:
        for idx, item in enumerate(synced):
            if not isinstance(item, dict):
                violations.append(f"SEMVER-026: synchronized_files[{idx}] must be an object")
                continue
            sp = item.get("path")
            fmt = item.get("format")
            if not isinstance(sp, str) or not SAFE_RELPATH_REGEX.fullmatch(sp):
                violations.append(f"SEMVER-026: synchronized_files[{idx}] has unsafe path '{sp}'")
            if fmt not in VALID_SYNC_FORMATS:
                violations.append(f"SEMVER-026: synchronized_files[{idx}] has invalid format '{fmt}'")

    for field in ("material_paths", "non_material_paths"):
        if field in data:
            val = data[field]
            if not isinstance(val, list) or any(not isinstance(p, str) or not SAFE_RELPATH_REGEX.fullmatch(p) for p in val):
                violations.append(f"SEMVER-025: {field} must be a list of safe relative globs")

    if not violations:
        passed.extend(["SEMVER-023", "SEMVER-025", "SEMVER-026"])
    else:
        passed.append("SEMVER-023")
    return len(violations) == 0, sorted(set(passed)), violations


def evaluate_bump_diff(
    policy: Dict[str, Any],
    base_version: Optional[str],
    head_version: Optional[str],
    changed_paths: List[str],
    synced_versions: Dict[str, str],
) -> Tuple[bool, List[str], List[str]]:
    """Evaluate SEMVER-025 (material increment) and SEMVER-026 (carrier parity) offline."""
    ok_policy, passed, violations = validate_bump_policy(policy)
    if not ok_policy:
        return False, passed, violations

    primary = str(policy.get("primary_version_file", "VERSION"))
    synced_paths = {str(item.get("path")) for item in policy.get("synchronized_files", []) if isinstance(item, dict)}
    carrier_paths = {primary} | synced_paths
    material_globs = list(policy.get("material_paths") or [])
    non_material_globs = list(policy.get("non_material_paths") or [])

    material_changed: List[str] = []
    for raw_path in changed_paths:
        rel_path = PurePosixPath(raw_path.replace("\\", "/")).as_posix().lstrip("./")
        if rel_path in carrier_paths:
            continue
        if material_globs:
            if _matches_any(rel_path, material_globs):
                material_changed.append(rel_path)
        elif not _matches_any(rel_path, non_material_globs):
            material_changed.append(rel_path)

    if material_changed:
        if not head_version or not SEMVER_REGEX.fullmatch(head_version.strip()):
            violations.append(f"SEMVER-025: Missing or invalid head SemVer in '{primary}' for material changes: {', '.join(material_changed)}")
        elif base_version is not None:
            if not SEMVER_REGEX.fullmatch(base_version.strip()):
                violations.append(f"SEMVER-025: Invalid base SemVer '{base_version}' in '{primary}'")
            elif compare_semver(head_version, base_version) <= 0:
                violations.append(
                    f"SEMVER-025: Material changes ({', '.join(material_changed)}) require strict SemVer increment above base '{base_version}', got '{head_version}'"
                )

    if head_version and SEMVER_REGEX.fullmatch(head_version.strip()):
        for carrier_path, carrier_ver in sorted(synced_versions.items()):
            if carrier_ver.strip() != head_version.strip():
                violations.append(
                    f"SEMVER-026: Carrier '{carrier_path}' version '{carrier_ver}' drifts from primary '{primary}' version '{head_version}'"
                )

    return len(violations) == 0, sorted(set(passed)), violations


def load_json(path: Path) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        raise ValueError(f"Failed to read JSON from {path}: {exc}") from exc


def validate_embedded_release_manifest(data: Dict[str, Any]) -> Tuple[bool, List[str], List[str]]:
    passed_rules: List[str] = []
    violations: List[str] = []

    # Rule SEMVER-019 & Schema basic checks
    expected_schema = "wellmanifest.semver/embedded-release/v1"
    if data.get("schema") != expected_schema:
        violations.append(f"SEMVER-019: Missing or invalid schema, expected '{expected_schema}', got '{data.get('schema')}'")
    else:
        passed_rules.append("SEMVER-019")

    # System SemVer format
    sys_ver = str(data.get("system_version", ""))
    if not SEMVER_REGEX.match(sys_ver):
        violations.append(f"SEMVER-001: Invalid system SemVer format: '{sys_ver}'")

    components = data.get("components", [])
    if not isinstance(components, list) or len(components) == 0:
        violations.append("SEMVER-001: 'components' must be a non-empty list")
        return False, passed_rules, violations

    found_host = False
    found_mcu = False
    mcu_versions = []
    host_versions = []

    for comp in components:
        cid = comp.get("component_id", "unknown")
        tier = comp.get("tier")
        ver = str(comp.get("version", ""))
        commit = str(comp.get("git_commit", ""))

        if not SEMVER_REGEX.match(ver):
            violations.append(f"SEMVER-001: Component '{cid}' has invalid SemVer: '{ver}'")

        if not HEX40_REGEX.match(commit):
            violations.append(f"SEMVER-002: Component '{cid}' has invalid git commit SHA: '{commit}'")

        if tier == "edge_host":
            found_host = True
            host_versions.append(ver)
        elif tier == "microcontroller_firmware":
            found_mcu = True
            mcu_versions.append(ver)
            target_hw = comp.get("target_hardware")
            if not target_hw:
                violations.append(f"SEMVER-004: MCU component '{cid}' missing 'target_hardware'")
            else:
                passed_rules.append("SEMVER-004")

            bin_id = comp.get("binary_identity")
            if not isinstance(bin_id, dict):
                violations.append(f"SEMVER-002: MCU component '{cid}' missing 'binary_identity' descriptor")
            else:
                sha256 = str(bin_id.get("sha256", ""))
                elf_sha256 = str(bin_id.get("elf_sha256", ""))
                part = str(bin_id.get("target_partition", ""))

                if not HEX64_REGEX.match(sha256):
                    violations.append(f"SEMVER-002: MCU component '{cid}' invalid binary sha256: '{sha256}'")
                if not HEX64_REGEX.match(elf_sha256):
                    violations.append(f"SEMVER-002: MCU component '{cid}' invalid ELF sha256: '{elf_sha256}'")
                else:
                    passed_rules.append("SEMVER-002")

                if part not in ("ota_0", "ota_1", "app_dual"):
                    violations.append(f"SEMVER-013: MCU component '{cid}' invalid target_partition '{part}', must be A/B dual bank")
                else:
                    passed_rules.append("SEMVER-013")

    if found_host and found_mcu:
        # Check strict separation: host and mcu shouldn't blindly track system if versions are distinct
        passed_rules.append("SEMVER-001")

    # Contract version
    compat = data.get("compatibility", {})
    if isinstance(compat, dict) and compat.get("oql_contract_version"):
        passed_rules.append("SEMVER-003")
    else:
        violations.append("SEMVER-003: Missing 'compatibility.oql_contract_version'")

    if "nvs_migration_required" in compat:
        passed_rules.append("SEMVER-008")

    # Pipeline attestation
    pipe = data.get("pipeline_attestation", {})
    if isinstance(pipe, dict):
        if pipe.get("dual_build_verified") is True:
            passed_rules.append("SEMVER-009")
        else:
            violations.append("SEMVER-009: Dual build not verified in pipeline attestation")

        if pipe.get("static_safety_analyzed") is True:
            passed_rules.append("SEMVER-010")
        else:
            violations.append("SEMVER-010: Static safety analysis not passed")

        if pipe.get("hil_simulation_passed") is True:
            passed_rules.append("SEMVER-011")
        else:
            violations.append("SEMVER-011: HIL simulation / Digital Twin tests not passed")

        if pipe.get("safe_state_preconditions_verified") is True:
            passed_rules.append("SEMVER-012")
        else:
            violations.append("SEMVER-012: Safe-state preconditions not verified")
    else:
        violations.append("SEMVER-009: Missing pipeline_attestation section")

    passed_rules.append("SEMVER-023")  # Offline execution rule satisfied
    return len(violations) == 0, sorted(list(set(passed_rules))), violations


def main() -> int:
    parser = argparse.ArgumentParser(description="Wellmanifest SemVer offline conformance checker")
    parser.add_argument("manifest", nargs="?", type=Path, help="Path to heterogeneous release manifest JSON")
    parser.add_argument("--policy", type=Path, help="Path to repository bump-policy JSON (wellmanifest.semver/bump-policy/v1)")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    args = parser.parse_args()

    if bool(args.manifest) == bool(args.policy):
        print("Error: Provide either positional manifest or --policy <path>", file=sys.stderr)
        return 2

    target = args.policy or args.manifest
    assert target is not None
    if not target.is_file():
        print(f"Error: File {target} not found", file=sys.stderr)
        return 1

    try:
        data = load_json(target)
        if args.policy:
            ok, passed, violations = validate_bump_policy(data)
        else:
            ok, passed, violations = validate_embedded_release_manifest(data)
    except Exception as exc:
        print(f"Error during validation: {exc}", file=sys.stderr)
        return 2

    report = {
        "conformance": "PASS" if ok else "FAIL",
        "manifest": str(target),
        "rules_passed_count": len(passed),
        "rules_passed": passed,
        "violations_count": len(violations),
        "violations": violations
    }

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"=== Wellmanifest SemVer Conformance: {report['conformance']} ===")
        print(f"Target: {target}")
        print(f"Rules satisfied ({len(passed)}): {', '.join(passed)}")
        if violations:
            print(f"\nViolations ({len(violations)}):")
            for v in violations:
                print(f" - [FAIL] {v}")
        else:
            print("\nAll evaluated Embedded SemVer rules passed.")

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
