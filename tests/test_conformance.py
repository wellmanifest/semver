#!/usr/bin/env python3
"""Unit tests for wellmanifest/semver conformance checker."""
import copy
from pathlib import Path
import sys
import unittest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from operations.conformance import load_json, validate_embedded_release_manifest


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


if __name__ == "__main__":
    unittest.main()
