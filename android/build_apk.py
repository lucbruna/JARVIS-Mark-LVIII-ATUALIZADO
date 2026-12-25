"""Build the JARVIS Mark LVIII Android companion APK with the Android SDK.

Works on Windows, Linux and macOS without Buildozer/WSL. The app is a native
WebView client for the desktop dashboard (dashboard/server.py) with a native
PCM16 microphone streamer; see docs/ANDROID.md.

Pipeline (all errors surfaced with the exact command that failed):
    aapt2 compile -> aapt2 link -> javac -> jar -> d8 -> zipalign -> apksigner

Usage:
    python android/build_apk.py
    python android/build_apk.py --output path/to/JARVIS.apk
    python android/build_apk.py --keystore my.keystore --storepass ... --keyalias ...
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = Path(__file__).resolve().parent / "app" / "src" / "main"
MANIFEST = APP / "AndroidManifest.xml"
RES = APP / "res"
JAVA = APP / "java"
BUILD = Path(__file__).resolve().parent / "build"
DEFAULT_OUT = Path(__file__).resolve().parent / "apk" / "JARVIS-Mark-LVIII-debug.apk"
MIN_API = 24
TARGET_API = 36
VERSION_CODE = "58"
VERSION_NAME = "58.0.0"


def _exe(name: str) -> str:
    """Tool name with the platform's executable suffix."""
    return name + (".exe" if os.name == "nt" else "")


def _tool_present(bt: Path, name: str) -> bool:
    """d8/apksigner ship as .bat wrappers on Windows, shell scripts on Unix."""
    candidates = [bt / _exe(name), bt / (name + ".bat"), bt / name]
    if name in ("d8", "apksigner"):
        candidates.append(bt / "lib" / (name + ".jar"))
    return any(p.exists() for p in candidates)


def _tool_cmd(bt: Path, java: str, name: str) -> list[str]:
    """Invoke Java-based SDK tools directly, avoiding .bat/cmd shell quoting."""
    if name == "d8" and (bt / "lib" / "d8.jar").exists():
        return [java, "-Xmx1024M", "-cp", str(bt / "lib" / "d8.jar"),
                "com.android.tools.r8.D8"]
    if name == "apksigner" and (bt / "lib" / "apksigner.jar").exists():
        return [java, "-Xmx1024M", "-jar", str(bt / "lib" / "apksigner.jar")]
    direct = bt / _exe(name)
    if direct.exists():
        return [str(direct)]
    script = bt / (name + ".bat")
    if script.exists():
        return ["cmd", "/c", str(script)]
    return [str(bt / name)]


def _candidates(sdk: Path | None, build_tools: str | None, platform: str | None):
    roots = []
    if sdk:
        roots.append(sdk)
    for var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if os.environ.get(var):
            roots.append(Path(os.environ[var]))
    if os.name == "nt":
        roots.append(Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk")
    else:
        roots.append(Path.home() / "Android" / "Sdk")
    seen = set()
    sdk_root = None
    for r in roots:
        if r and r.is_dir() and str(r) not in seen:
            seen.add(str(r))
            if (r / "platforms").is_dir() or (r / "build-tools").is_dir():
                sdk_root = r
                break
    if sdk_root is None:
        raise RuntimeError(
            "Android SDK not found. Set ANDROID_HOME or pass --sdk <path>."
        )

    if build_tools:
        bt = sdk_root / "build-tools" / build_tools
        if not bt.is_dir():
            raise RuntimeError(f"build-tools {build_tools} not found in {sdk_root}")
    else:
        avail = sorted(
            (p for p in (sdk_root / "build-tools").iterdir() if p.is_dir()),
            key=lambda p: [int(x) if x.isdigit() else x for x in p.name.split(".")],
        )
        bt = None
        for p in reversed(avail):
            if all(_tool_present(p, t) for t in ("aapt2", "aapt", "d8", "zipalign", "apksigner")):
                bt = p
                break
        if bt is None:
            raise RuntimeError(
                f"No complete build-tools in {sdk_root / 'build-tools'} "
                "(need aapt2, d8, zipalign, apksigner)."
            )

    if platform:
        plat = sdk_root / "platforms" / platform
    else:
        avail = sorted(
            (p for p in (sdk_root / "platforms").iterdir()
             if p.is_dir() and (p / "android.jar").exists()),
            key=lambda p: [int(x) if x.isdigit() else 0 for x in p.name.split("-")[-1].split(".")],
        )
        plat = avail[-1] if avail else None
    if plat is None or not (plat / "android.jar").exists():
        raise RuntimeError(f"Android platform with android.jar not found in {sdk_root / 'platforms'}")

    return sdk_root, bt, plat


def _run(cmd: list[str], *, env=None) -> str:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    res = subprocess.run(
        [str(c) for c in cmd],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
    )
    if res.stdout.strip():
        print(res.stdout.strip(), flush=True)
    if res.returncode != 0:
        if res.stderr.strip():
            print(res.stderr.strip(), file=sys.stderr, flush=True)
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(str(c) for c in cmd)}")
    if res.stderr.strip():
        print(res.stderr.strip(), flush=True)
    return res.stdout


def _jdk() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME")
    if java_home and (Path(java_home) / "bin" / _exe("javac")).exists():
        return str(Path(java_home) / "bin" / _exe("javac")), str(Path(java_home) / "bin" / _exe("java"))
    javac = shutil.which("javac")
    java = shutil.which("java")
    if not javac or not java:
        raise RuntimeError("JDK not found. Install JDK 17+ and set JAVA_HOME.")
    return javac, java


def _ensure_debug_keystore(path: Path, storepass: str, alias: str, keypass: str) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    keytool = shutil.which("keytool")
    if not keytool:
        raise RuntimeError("keytool not found (comes with the JDK).")
    _run([
        keytool, "-genkeypair", "-keystore", path,
        "-storepass", storepass, "-alias", alias, "-keypass", keypass,
        "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
        "-dname", "CN=JARVIS Android Debug,O=JARVIS,C=BR",
    ])


def build(args) -> Path:
    sdk, bt, plat = _candidates(args.sdk, args.build_tools, args.platform)
    javac, java = _jdk()
    android_jar = plat / "android.jar"
    aapt2 = _tool_cmd(bt, java, "aapt2")
    aapt = _tool_cmd(bt, java, "aapt")
    d8 = _tool_cmd(bt, java, "d8")
    zipalign = _tool_cmd(bt, java, "zipalign")
    apksigner = _tool_cmd(bt, java, "apksigner")

    print(f"SDK: {sdk}\nbuild-tools: {bt.name}\nplatform: {plat.name}")
    for d in ("compiled", "gen", "classes", "dex", "outputs/apk"):
        p = BUILD / d
        if p.exists():
            shutil.rmtree(p)
        p.mkdir(parents=True, exist_ok=True)

    # 1. Compile resources and link the base APK (manifest + resources).
    res_zip = BUILD / "compiled" / "res.zip"
    _run([*aapt2, "compile", "--dir", RES, "-o", res_zip])
    base = BUILD / "base.apk"
    _run([
        *aapt2, "link", "-o", base, "-I", android_jar,
        "--manifest", MANIFEST,
        "--min-sdk-version", str(MIN_API),
        "--target-sdk-version", str(TARGET_API),
        "--version-code", VERSION_CODE,
        "--version-name", VERSION_NAME,
        "--java", BUILD / "gen",
        "--auto-add-overlay",
        "-R", res_zip,
    ])

    # 2. Compile Java 8 bytecode against android.jar, then dex with d8.
    sources = sorted(JAVA.rglob("*.java"))
    if not sources:
        raise RuntimeError(f"No Java sources under {JAVA}")
    classes = BUILD / "classes"
    _run([
        javac, "-source", "8", "-target", "8",
        "-bootclasspath", android_jar, "-Xlint:-options",
        "-encoding", "UTF-8", "-d", classes, *sources,
    ])
    classes_jar = BUILD / "classes.jar"
    _run([shutil.which("jar") or str(Path(javac).parent / _exe("jar")),
          "cf", classes_jar, "-C", classes, "."])
    _run([*d8, "--lib", android_jar, "--min-api", str(MIN_API),
          "--output", BUILD / "dex", classes_jar])

    # 3. Add classes.dex to the base APK.
    dex = BUILD / "dex" / "classes.dex"
    if not dex.exists():
        raise RuntimeError("d8 did not produce classes.dex")
    with zipfile.ZipFile(base, "a", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(dex, "classes.dex")

    # 4. Align then sign (signature must be applied to the aligned APK).
    aligned = BUILD / "aligned.apk"
    _run([*zipalign, "-f", "-p", "4", base, aligned])

    keystore = Path(args.keystore).expanduser() if args.keystore else Path.home() / ".android" / "debug.keystore"
    _ensure_debug_keystore(keystore, args.storepass, args.keyalias, args.keypass)
    out = Path(args.output).expanduser().resolve() if args.output else DEFAULT_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    _run([
        *apksigner, "sign",
        "--ks", keystore,
        "--ks-pass", f"pass:{args.storepass}",
        "--key-pass", f"pass:{args.keypass}",
        "--ks-key-alias", args.keyalias,
        "--min-sdk-version", str(MIN_API),
        "--out", out, aligned,
    ])

    # 5. Verify signature and print package identity.
    _run([*apksigner, "verify", "--verbose", "--print-certs", out])
    _run([*aapt, "dump", "badging", out])
    print(f"\nAPK OK: {out} ({out.stat().st_size:,} bytes)")
    return out


def main() -> int:
    p = argparse.ArgumentParser(description="Build the JARVIS Android companion APK")
    p.add_argument("--sdk", help="Android SDK root (otherwise auto-detected)")
    p.add_argument("--build-tools", help="build-tools version, e.g. 36.0.0")
    p.add_argument("--platform", help="platform directory, e.g. android-36")
    p.add_argument("--keystore", help="signing keystore (default ~/.android/debug.keystore)")
    p.add_argument("--storepass", default="android")
    p.add_argument("--keyalias", default="androiddebugkey")
    p.add_argument("--keypass", default="android")
    p.add_argument("--output", help="output APK path")
    try:
        build(p.parse_args())
        return 0
    except Exception as e:
        print(f"\n[APK BUILD ERROR] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
