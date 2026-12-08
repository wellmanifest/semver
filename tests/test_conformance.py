#!/usr/bin/env python3
"""Unit tests for wellmanifest/semver conformance checker."""
import copy
from pathlib import Path
import sys
import unittest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

import subprocess
from operations.conformance import (
    compare_semver,
    evaluate_bump_diff,
    load_json,
    validate_bump_policy,
    validate_embedded_release_manifest,
)


class TestSemVerConformance(unittest.TestCase):
    def setUp(self):
        self.example_path = Path(__file__).resolve().parents[1] / "examples/heterogeneous-release-manifest.json"
        self.manifest = load_json(self.example_path)

    def test_example_manifest_passes(self):
        ok, passed, violations = validate_embedded_release_manifest(self.manifest)
        self.assertTrue(ok, f"Expected manifest to pass, got violations: {violations}")
        self.assertIn("SEMVER-001", passed)
        self.assertIn("SEMVER-002", passed)
        self.assertIn("SEMVER-012", passed)
        self.assertEqual(len(violations), 0)

    def test_invalid_system_semver_fails(self):
        data = copy.deepcopy(self.manifest)
        data["system_version"] = "1.0"  # Invalid semver (missing patch)
        ok, _, violations = validate_embedded_release_manifest(data)
        self.assertFalse(ok)
        self.assertTrue(any("SEMVER-001" in v and "Invalid system SemVer" in v for v in violations))

    def test_missing_mcu_elf_sha256_fails(self):
        data = copy.deepcopy(self.manifest)
        for comp in data["components"]:
            if comp.get("tier") == "microcontroller_firmware":
                del comp["binary_identity"]["elf_sha256"]
        ok, _, violations = validate_embedded_release_manifest(data)
        self.assertFalse(ok)
        self.assertTrue(any("SEMVER-002" in v for v in violations))

    def test_unsafe_preconditions_fail(self):
        data = copy.deepcopy(self.manifest)
        data["pipeline_attestation"]["safe_state_preconditions_verified"] = False
        ok, _, violations = validate_embedded_release_manifest(data)
        self.assertFalse(ok)
        self.assertTrue(any("SEMVER-012" in v for v in violations))

    def test_missing_hil_simulation_fails(self):
        data = copy.deepcopy(self.manifest)
        data["pipeline_attestation"]["hil_simulation_passed"] = False
        ok, _, violations = validate_embedded_release_manifest(data)
        self.assertFalse(ok)
        self.assertTrue(any("SEMVER-011" in v for v in violations))

    def test_invalid_ota_partition_fails(self):
        data = copy.deepcopy(self.manifest)
        for comp in data["components"]:
            if comp.get("tier") == "microcontroller_firmware":
                comp["binary_identity"]["target_partition"] = "factory_bootloader"
        ok, _, violations = validate_embedded_release_manifest(data)
        self.assertFalse(ok)
        self.assertTrue(any("SEMVER-013" in v for v in violations))

    def test_hardware_matrix_schema_validation(self):
        import jsonschema
        matrix_path = Path(__file__).resolve().parents[1] / "examples/hardware-matrix.json"
        schema_path = Path(__file__).resolve().parents[1] / "schemas/hardware-matrix.schema.json"
        matrix_data = load_json(matrix_path)
        schema_data = load_json(schema_path)
        jsonschema.validate(instance=matrix_data, schema=schema_data)

    def test_bump_policy_schema_and_validation(self):
        import jsonschema
        root = Path(__file__).resolve().parents[1]
        policy_data = load_json(root / "examples/bump-policy.json")
        schema_data = load_json(root / "schemas/bump-policy.schema.json")
        jsonschema.validate(instance=policy_data, schema=schema_data)
        ok, passed, violations = validate_bump_policy(policy_data)
        self.assertTrue(ok, f"Expected bump-policy to pass: {violations}")
        self.assertIn("SEMVER-025", passed)
        self.assertIn("SEMVER-026", passed)

    def test_evaluate_bump_diff_matrix(self):
        root = Path(__file__).resolve().parents[1]
        policy = load_json(root / "examples/bump-policy.json")

        # Material change + strict patch/minor/major bump -> PASS
        for bumped in ("1.0.1", "1.1.0", "2.0.0"):
            ok, _, violations = evaluate_bump_diff(
                policy, "1.0.0", bumped, ["src/app.py"], {"pyproject.toml": bumped, "package.json": bumped}
            )
            self.assertTrue(ok, violations)

        # Material change without bump -> FAIL SEMVER-025
        ok, _, violations = evaluate_bump_diff(
            policy, "1.0.0", "1.0.0", ["src/app.py"], {"pyproject.toml": "1.0.0", "package.json": "1.0.0"}
        )
        self.assertFalse(ok)
        self.assertTrue(any("SEMVER-025" in v for v in violations))

        # Downgrade -> FAIL SEMVER-025 (including prerelease < release)
        self.assertEqual(compare_semver("1.0.1-alpha.1", "1.0.1"), -1)
        ok, _, violations = evaluate_bump_diff(
            policy, "1.0.1", "1.0.1-alpha.1", ["scripts/run.sh"], {"pyproject.toml": "1.0.1-alpha.1"}
        )
        self.assertFalse(ok)
        self.assertTrue(any("SEMVER-025" in v for v in violations))

        # Non-material-only change without bump -> PASS
        ok, _, violations = evaluate_bump_diff(
            policy, "1.0.0", "1.0.0", ["docs/guide.md", "tests/test_x.py"], {"pyproject.toml": "1.0.0"}
        )
        self.assertTrue(ok, violations)

        # Initial VERSION introduction -> PASS
        ok, _, violations = evaluate_bump_diff(
            policy, None, "2.0.1", ["src/app.py"], {"pyproject.toml": "2.0.1"}
        )
        self.assertTrue(ok, violations)

        # Secondary carrier drift -> FAIL SEMVER-026
        ok, _, violations = evaluate_bump_diff(
            policy, "1.0.0", "1.0.1", ["src/app.py"], {"pyproject.toml": "1.0.1", "package.json": "1.0.0"}
        )
        self.assertFalse(ok)
        self.assertTrue(any("SEMVER-026" in v for v in violations))

    def test_cli_policy_validation(self):
        root = Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, "operations/conformance.py", "--policy", "examples/bump-policy.json", "--json"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn('"conformance": "PASS"', proc.stdout)


if __name__ == "__main__":
    unittest.main()
