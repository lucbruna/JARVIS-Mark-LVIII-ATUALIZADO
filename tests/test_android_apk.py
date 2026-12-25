"""Android companion: manifest, SDK build config and pairing alignment.

Static checks run everywhere. The signed-APK check runs only when the built
artifact is present (produced by `python android/build_apk.py`).
"""
import re
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ANDROID = ROOT / "android"
MANIFEST = ANDROID / "app" / "src" / "main" / "AndroidManifest.xml"
JAVA_DIR = ANDROID / "app" / "src" / "main" / "java"
LOGIN_HTML = ROOT / "dashboard" / "static" / "login.html"
SERVER_PY = ROOT / "dashboard" / "server.py"
APK = ANDROID / "apk" / "JARVIS-Mark-LVIII-debug.apk"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


class AndroidManifestTest(unittest.TestCase):
    def setUp(self):
        self.tree = ET.parse(MANIFEST)
        self.root = self.tree.getroot()

    def test_package_and_permissions(self):
        self.assertEqual(self.root.attrib["package"], "com.fatihmakes.jarvisremote")
        perms = {p.attrib[ANDROID_NS + "name"] for p in self.root.findall("uses-permission")}
        self.assertIn("android.permission.INTERNET", perms)
        self.assertIn("android.permission.RECORD_AUDIO", perms)

    def test_main_activity_is_exported_with_launcher(self):
        acts = self.root.findall("./application/activity")
        main = [a for a in acts if a.attrib.get(ANDROID_NS + "name") == ".MainActivity"]
        self.assertEqual(len(main), 1)
        self.assertEqual(main[0].attrib[ANDROID_NS + "exported"], "true")
        actions = [f.find("action").attrib[ANDROID_NS + "name"]
                   for f in main[0].findall("intent-filter") if f.find("action") is not None]
        self.assertIn("android.intent.action.MAIN", actions)
        self.assertIn("android.intent.action.VIEW", actions)


class AndroidSourceTest(unittest.TestCase):
    def test_java_sources_compile_without_lambdas(self):
        # javac -bootclasspath android.jar has no LambdaMetafactory; keep sources
        # free of lambdas so the SDK-only build path stays reliable.
        sources = list(JAVA_DIR.rglob("*.java"))
        self.assertTrue(sources)
        for src in sources:
            text = src.read_text(encoding="utf-8")
            self.assertNotIn("->", text, f"lambda in {src.name} breaks android.jar bootclasspath")
            self.assertTrue(text.startswith("package com.fatihmakes.jarvisremote;"))

    def test_phone_mic_matches_dashboard_protocol(self):
        main = (JAVA_DIR / "com" / "fatihmakes" / "jarvisremote" / "MainActivity.java").read_text(encoding="utf-8")
        mic = (JAVA_DIR / "com" / "fatihmakes" / "jarvisremote" / "PhoneMicClient.java").read_text(encoding="utf-8")
        server = SERVER_PY.read_text(encoding="utf-8")
        self.assertIn("/ws/phone-audio?token=", main)
        self.assertIn("sessionStorage.getItem('jarvis_token')", main)
        self.assertIn('@app.websocket("/ws/phone-audio")', server)
        self.assertIn("Upgrade: websocket", mic)
        self.assertIn("AudioRecord", main)
        self.assertIn("16000", main)

    def test_microphone_tls_uses_user_accepted_certificate_pin(self):
        main = (JAVA_DIR / "com" / "fatihmakes" / "jarvisremote" / "MainActivity.java").read_text(encoding="utf-8")
        mic = (JAVA_DIR / "com" / "fatihmakes" / "jarvisremote" / "PhoneMicClient.java").read_text(encoding="utf-8")
        self.assertIn('putString(pinKey, pin)', main)
        self.assertIn('getByteArray("x509-certificate")', main)
        self.assertIn('mic.connect(wsUrl, expectedFingerprint)', main)
        self.assertIn("Dashboard certificate pin mismatch", mic)
        self.assertIn("getDefaultHostnameVerifier", mic)
        self.assertNotIn("trustAllSocketFactory", mic)
        self.assertIn("sameOrigin(request.getOrigin().toString(), dashboard)", main)
        self.assertIn("request.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE})", main)
        self.assertIn('!isPrivateHttpHost(uri.getHost())', main)
        self.assertIn("Unencrypted dashboard connections are limited to private LAN addresses", main)

    def test_build_script_and_wrapper_exist(self):
        self.assertTrue((ANDROID / "build_apk.py").is_file())
        self.assertTrue((ANDROID / "build_apk.ps1").is_file())
        script = (ANDROID / "build_apk.py").read_text(encoding="utf-8")
        for stage in ("aapt2", "javac", "d8", "zipalign", "apksigner"):
            self.assertIn(stage, script)


class PairingAlignmentTest(unittest.TestCase):
    def test_login_form_accepts_the_eight_character_server_key(self):
        login = LOGIN_HTML.read_text(encoding="utf-8")
        server = SERVER_PY.read_text(encoding="utf-8")
        self.assertIn("range(8)", server)
        self.assertIn('maxlength="8"', login)
        self.assertIn("key.length < 8", login)
        self.assertIn("inp.value.length === 8", login)

    def test_buildozer_spec_is_sdk_consistent(self):
        spec = (ROOT / "buildozer.spec").read_text(encoding="utf-8")
        self.assertIn("package.name = jarvislviii", spec)
        self.assertIn("android.api = 36", spec)
        self.assertIn("android.sdk = 36", spec)
        self.assertIn("android.ndk = 27c", spec)
        self.assertIn("cryptography", spec)
        self.assertIn("RECORD_AUDIO", spec)


@unittest.skipUnless(APK.is_file(), "signed APK not built (run python android/build_apk.py)")
class BuiltApkTest(unittest.TestCase):
    def test_apk_has_dex_manifest_and_mipmap_icons(self):
        with zipfile.ZipFile(APK) as zf:
            names = set(zf.namelist())
            self.assertIn("classes.dex", names)
            self.assertIn("AndroidManifest.xml", names)
            self.assertIn("resources.arsc", names)
            self.assertTrue(any(n.startswith("res/mipmap-") for n in names))
            # zipalign aligns uncompressed payloads to 4 bytes; the padding
            # lives in the local header's extra field (not in ZipInfo.extra).
            raw = APK.read_bytes()
            for info in zf.infolist():
                if info.compress_type == zipfile.ZIP_STORED:
                    extra_len = int.from_bytes(
                        raw[info.header_offset + 28:info.header_offset + 30], "little")
                    data_offset = (info.header_offset + 30
                                   + len(info.filename.encode("utf-8")) + extra_len)
                    self.assertEqual(data_offset % 4, 0, info.filename)
        # APK Signing Block magic is present in signed APKs.
        self.assertIn(b"APK Sig Block 42", raw)

    def test_badging_reports_expected_package_and_sdk(self):
        import os
        import shutil
        import subprocess
        sdk = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
                   or Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk")
        tools = sorted((sdk / "build-tools").glob("*"), reverse=True)
        aapt = next((t / ("aapt.exe" if os.name == "nt" else "aapt")
                     for t in tools if (t / ("aapt.exe" if os.name == "nt" else "aapt")).exists()), None)
        if aapt is None:
            self.skipTest("aapt not available")
        out = subprocess.check_output([str(aapt), "dump", "badging", str(APK)], text=True)
        self.assertIn("name='com.fatihmakes.jarvisremote'", out)
        self.assertIn("sdkVersion:'24'", out)
        self.assertIn("targetSdkVersion:'36'", out)
        self.assertIn("uses-permission: name='android.permission.RECORD_AUDIO'", out)
        self.assertIn("launchable-activity: name='com.fatihmakes.jarvisremote.MainActivity'", out)


if __name__ == "__main__":
    unittest.main()
