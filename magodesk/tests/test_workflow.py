"""The generated build workflow and the warm-up workflow. Run: python3 -m unittest discover -s magodesk/tests"""
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BUILD = (ROOT / ".github/workflows/magodesk-build.yml").read_text(encoding="utf-8")
RELEASE = (ROOT / ".github/workflows/magodesk-release.yml").read_text(encoding="utf-8")
JOBS = yaml.safe_load(BUILD)["jobs"]


def names(job):
    return [s.get("name") or s.get("uses", "")[:30] for s in JOBS[job]["steps"]]


class NoCache(unittest.TestCase):
    def test_a_published_build_restores_no_compiler_cache(self):
        # upstream dropped rust-cache and forbids caches in builds that publish; the generator adds none back
        self.assertNotIn("uses: Swatinem/rust-cache", BUILD)
        self.assertNotIn("uses: actions/cache@", BUILD)
        self.assertNotIn("vcpkg-binary-cache", BUILD)
class UpstreamTests(unittest.TestCase):
    def test_its_own_test_steps_have_a_switch_and_are_off_by_default(self):
        # With the captive settings applied, upstream's network/key-exchange tests fail or hang; a warm-up must not run them.
        self.assertEqual(BUILD.count("inputs.run-tests"), 3)
        spec = yaml.safe_load(BUILD)[True]["workflow_call"]["inputs"]["run-tests"]
        self.assertEqual((spec["type"], spec["default"]), ("boolean", False))

    def test_the_release_does_not_turn_them_on(self):
        self.assertNotIn("run-tests", RELEASE)


class Publishing(unittest.TestCase):
    def test_the_jobs_that_could_write_are_skipped_by_the_upload_flag(self):
        for job, body in JOBS.items():
            if (body.get("permissions") or {}).get("contents") == "write":
                self.assertIn("inputs.upload-artifact", str(body.get("if")), job)
    def test_every_publishing_step_of_the_build_has_the_upload_guard(self):
        for job, body in JOBS.items():
            for s in body.get("steps", []) or []:
                uses = s.get("uses") or ""
                if "action-gh-release" in uses:
                    self.assertIn("UPLOAD_ARTIFACT", str(s.get("if")), f"{job}: {s.get('name')}")
    def test_the_release_workflow_publishes(self):
        self.assertIn("upload-artifact: true", RELEASE)
        self.assertNotIn("upload-artifact: false", RELEASE)
class SignUpdate(unittest.TestCase):
    job = JOBS["sign-update-metadata"]
    text = BUILD[BUILD.index("\n  sign-update-metadata:"):]

    def test_it_only_runs_for_a_stable_tag_that_was_published(self):
        cond = self.job["if"]
        self.assertIn("inputs.upload-artifact", cond)
        self.assertIn("!contains(inputs.upload-tag, '-')", cond)
        self.assertIn("build-for-windows-flutter", self.job["needs"])

    def test_it_signs_only_the_windows_installable_packages_of_our_repository(self):
        self.assertEqual(self.text.count("--artifact windows"), 4)
        self.assertNotIn("macos", self.text)
        self.assertNotIn("rustdesk/rustdesk", self.text)
        self.assertIn('https://github.com/${GITHUB_REPOSITORY}/releases/download', self.text)
        self.assertIn("--package-id rustdesk", self.text)

    def test_it_verifies_before_it_publishes_and_the_metadata_goes_last(self):
        n = [s.get("name") for s in self.job["steps"]]
        self.assertLess(n.index("Verify update metadata"), n.index("Attach the signature, then the metadata"))
        run = self.job["steps"][-1]["run"]
        self.assertLess(run.index("rustdesk-update.json.sig"), run.index("rustdesk-update.json "))

    def test_only_the_signing_step_reads_the_seed(self):
        self.assertEqual(BUILD.count("secrets.RUSTDESK_UPDATE_ED25519_SEED"), 2)  # validate-keys (upstream) + signing
        for s in self.job["steps"]:
            if "RUSTDESK_UPDATE_ED25519_SEED" in str(s.get("env")):
                self.assertEqual(s["name"], "Sign update metadata")

    def test_the_public_key_reaches_the_build_and_the_preflight(self):
        self.assertIn('RUSTDESK_UPDATE_ED25519_PUBLIC_KEY: "${{ vars.RUSTDESK_UPDATE_ED25519_PUBLIC_KEY }}"', BUILD)
        self.assertIn("RUSTDESK_UPDATE_ED25519_PUBLIC_KEY: ${{ vars.RUSTDESK_UPDATE_ED25519_PUBLIC_KEY }}", RELEASE)

    def test_a_build_without_the_public_key_stops_before_compiling(self):
        self.assertIn("RUSTDESK_UPDATE_ED25519_PUBLIC_KEY is required", BUILD)


if __name__ == "__main__":
    unittest.main()
