import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SchemaHostTest(unittest.TestCase):
    def test_schemas_use_the_canonical_host(self):
        for path in sorted((ROOT / "schemas").glob("*.schema.json")):
            with self.subTest(path.name):
                schema_id = json.loads(path.read_text(encoding="utf-8"))["$id"]
                self.assertTrue(schema_id.startswith("https://wellmanifest.com/schemas/semver/"), schema_id)

    def test_examples_name_an_existing_schema(self):
        ids = {json.loads(p.read_text(encoding="utf-8"))["$id"] for p in (ROOT / "schemas").glob("*.schema.json")}
        for path in sorted((ROOT / "examples").glob("*.json")):
            with self.subTest(path.name):
                declared = json.loads(path.read_text(encoding="utf-8")).get("$schema")
                if declared is not None:
                    self.assertIn(declared, ids)

    def test_version_carriers_match(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        for name in ("policy.json", "dsl-manifest.json"):
            self.assertEqual(json.loads((ROOT / name).read_text(encoding="utf-8"))["version"], version, name)


if __name__ == "__main__":
    unittest.main()
