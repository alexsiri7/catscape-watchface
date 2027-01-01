"""Unit tests for check-manifest-privacy.sh (run: python3 -m unittest discover -s .github/scripts).

aapt2 is stubbed in a temporary ANDROID_HOME so failure modes can be tested without an Android SDK.
"""

import os
import pathlib
import shlex
import stat
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent / "check-manifest-privacy.sh"
APK_XMLTREE = '        A: http://schemas.android.com/apk/res/android:hasCode(0x0101000c)=false\n'
BUNDLE_XMLTREE = '        A: http://schemas.android.com/apk/res/android:hasCode(0x0101000c)=false (Raw: "false")\n'
CLEAN_PERMS = "package: net.interstellarai.catscape\n"


def run_check(aapt2_script, bash_flags=(), artifact="APK"):
    with tempfile.TemporaryDirectory() as tmp:
        if aapt2_script is not None:
            aapt2 = pathlib.Path(tmp) / "build-tools" / "37.0.0" / "aapt2"
            aapt2.parent.mkdir(parents=True)
            aapt2.write_text("#!/bin/sh\n" + aapt2_script)
            aapt2.chmod(aapt2.stat().st_mode | stat.S_IXUSR)
        env = {**os.environ, "ANDROID_HOME": tmp}
        cmd = ["bash", *bash_flags, "-c", f'source "{SCRIPT}"\ncheck_manifest_privacy "{artifact}" dummy.apk']
        return subprocess.run(cmd, env=env, capture_output=True, text=True)


def stub_aapt2(xmltree_out=APK_XMLTREE, xmltree_rc=0, perms_out=CLEAN_PERMS, perms_rc=0):
    return (
        'if [ "$2" = "xmltree" ]; then\n'
        f"  printf '%s' {shlex.quote(xmltree_out)}\n"
        f"  exit {xmltree_rc}\n"
        "fi\n"
        f"printf '%s' {shlex.quote(perms_out)}\n"
        f"exit {perms_rc}\n"
    )


class CheckManifestPrivacy(unittest.TestCase):
    def test_clean_apk_and_bundle_pass(self):
        for artifact, xmltree in (("APK", APK_XMLTREE), ("bundle", BUNDLE_XMLTREE)):
            for flags in ((), ("-e",), ("--noprofile", "--norc", "-eo", "pipefail")):
                with self.subTest(artifact=artifact, flags=flags):
                    res = run_check(stub_aapt2(xmltree_out=xmltree), flags, artifact=artifact)
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                    self.assertEqual(res.stdout, "")

    def test_permissions_aapt2_failure_fails_closed(self):
        stub = stub_aapt2(perms_out="", perms_rc=1)
        for flags in ((), ("-e",), ("--noprofile", "--norc", "-eo", "pipefail")):
            with self.subTest(flags=flags):
                res = run_check(stub, flags)
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("::error::", res.stdout)
                self.assertIn("could not read", res.stdout.lower())
                self.assertIn("manifest", res.stdout.lower())

    def test_xmltree_aapt2_failure_reports_read_error(self):
        stub = stub_aapt2(xmltree_out="", xmltree_rc=1)
        for flags in ((), ("-e",), ("--noprofile", "--norc", "-eo", "pipefail")):
            with self.subTest(flags=flags):
                res = run_check(stub, flags)
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("::error::", res.stdout)
                self.assertIn("could not read", res.stdout.lower())
                self.assertIn("manifest", res.stdout.lower())

    def test_missing_aapt2_binary_reports_read_error(self):
        res = run_check(None, ("--noprofile", "--norc", "-eo", "pipefail"))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("::error::", res.stdout)
        self.assertIn("could not read", res.stdout.lower())
        self.assertIn("manifest", res.stdout.lower())

    def test_declared_permissions_fail(self):
        perms = (
            CLEAN_PERMS
            + "uses-permission: name='android.permission.INTERNET'\n"
            + "uses-permission-sdk-23: name='android.permission.BODY_SENSORS'\n"
        )
        res = run_check(stub_aapt2(perms_out=perms))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("::error::", res.stdout)
        self.assertIn("android.permission.INTERNET", res.stdout)
        self.assertIn("android.permission.BODY_SENSORS", res.stdout)

    def test_non_false_or_missing_has_code_fails(self):
        for case, xmltree in (
            ("true", '        A: http://schemas.android.com/apk/res/android:hasCode(0x0101000c)=true\n'),
            ("missing", '      E: application (line=13)\n'),
        ):
            with self.subTest(case=case):
                res = run_check(stub_aapt2(xmltree_out=xmltree))
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("::error::", res.stdout)
                self.assertIn("hasCode", res.stdout)


if __name__ == "__main__":
    unittest.main()
