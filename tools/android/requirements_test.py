"""Keep Android SDK provisioning and Bazel requirements consistent."""

import tempfile
import unittest
from pathlib import Path

from tools.android.requirements import (
    PINS,
    api_level,
    configuration_errors,
)
from tools.setup import checkout


class RequirementsTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        # The modules' files and the provisioned packages, which the test declares as data.
        self.root = checkout.copy(Path(directory.name))

    def replace(self, path: str, before: str, after: str) -> None:
        target = self.root / path
        source = target.read_text()
        self.assertIn(before, source)
        target.write_text(source.replace(before, after))

    def test_repository_requirements_are_provisioned(self) -> None:
        self.assertEqual(configuration_errors(self.root), [])

    def test_reads_the_api_level_the_root_module_configures(self) -> None:
        self.assertEqual(api_level(self.root), "35")
        self.replace("MODULE.bazel", "api_level = 35", "api_level = 36")
        self.assertEqual(api_level(self.root), "36")

    def test_root_requires_an_explicit_native_ndk_api(self) -> None:
        self.replace("MODULE.bazel", "android_ndk.configure(api_level = 24)", "")
        self.assertEqual(
            configuration_errors(self.root),
            ["MODULE.bazel: expected one native Android NDK configure tag"],
        )

    def test_detects_an_ndk_api_bump(self) -> None:
        self.replace(
            "MODULE.bazel",
            "android_ndk.configure(api_level = 24)",
            "android_ndk.configure(api_level = 28)",
        )
        self.assertIn("Android NDK api_level 28", configuration_errors(self.root)[0])

    def test_detects_an_unprovisioned_module_api(self) -> None:
        self.replace("MODULE.bazel", "api_level = 35", "api_level = 999")
        errors = configuration_errors(self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn("MODULE.bazel: Android api_level 999", errors[0])

    def test_detects_a_build_tools_bump_missing_from_a_consumer(self) -> None:
        self.replace(
            PINS,
            '"build_tools": "35.0.0"',
            '"build_tools": "99.0.0"',
        )
        errors = configuration_errors(self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn("build_tools_version '35.0.0'", errors[0])

    def test_detects_an_unprovisioned_config_override(self) -> None:
        with (self.root / ".bazelrc").open("a") as bazelrc:
            bazelrc.write("build:x --@androidsdk//:api_level=999\n")
        errors = configuration_errors(self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn(".bazelrc:", errors[0])
        self.assertIn("api_level '999'", errors[0])

    def test_detects_an_unprovisioned_override_in_an_imported_bazelrc(self) -> None:
        with (self.root / "shared.bazelrc").open("a") as shared:
            shared.write("build:x --@androidsdk//:api_level=999\n")
        errors = configuration_errors(self.root)
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("shared.bazelrc:"), errors[0])
        self.assertIn("api_level '999'", errors[0])

    def test_finds_the_sdk_by_its_extension_under_any_proxy_name(self) -> None:
        self.replace("MODULE.bazel", "android_sdk = ", "sdk = ")
        self.replace(
            "MODULE.bazel",
            "android_sdk.configure(",
            "sdk.configure(",
        )
        self.replace("MODULE.bazel", "api_level = 35", "api_level = 999")
        errors = configuration_errors(self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn("MODULE.bazel: Android api_level 999", errors[0])

    def test_does_not_silently_skip_a_computed_requirement(self) -> None:
        self.replace(
            "MODULE.bazel",
            "api_level = 35",
            "api_level = selected_api",
        )
        errors = configuration_errors(self.root)
        self.assertEqual(len(errors), 1)
        self.assertIn("MODULE.bazel:", errors[0])


if __name__ == "__main__":
    unittest.main()
