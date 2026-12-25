# Buildozer specification for the JARVIS Mark LVIII Android companion.
#
# Ported from Jarvis-Mark-LVI-Atualizado and corrected for LVIII and the
# installed Android SDK (API 36 / build-tools 36.x / JDK 21):
#   * package.name must be lowercase (buildozer/p4a rejects "MarkLVIII");
#   * android.api / android.sdk / android.ndk matched to a working toolchain;
#   * cryptography added for the dashboard's self-signed TLS certificates;
#   * RECORD_AUDIO / foreground-service permissions added for the phone mic.
#
# Buildozer itself only runs on Linux (WSL or a Linux VM). On Windows you can
# build the native WebView companion APK directly with the Android SDK:
#   python android/build_apk.py
# See docs/ANDROID.md.

[app]
title = JARVIS Mark LVIII
package.name = jarvislviii
package.domain = com.fatihmakes
source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,json,md,html,js,ico,xml,svg
source.exclude_dirs = tests, .git, .venv, dist, dist_final, dist_nuitka, android/build, config/certs, config/__pycache__, __pycache__
version = 58.0.0
requirements = python3,kivy,requests,numpy,pillow,cryptography
orientation = portrait
fullscreen = 0
android.permissions = INTERNET,RECORD_AUDIO,CAMERA,POST_NOTIFICATIONS,FOREGROUND_SERVICE,FOREGROUND_SERVICE_MICROPHONE,READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE
android.api = 36
android.minapi = 24
android.sdk = 36
android.ndk = 27c
android.build_tools = 36.0.0
android.archs = arm64-v8a,armeabi-v7a
p4a.bootstrap = sdl2
ios.kivy_ios_url = https://github.com/kivy/kivy-ios
ios.kivy_ios_branch = master

[buildozer]
log_level = 2
warn_on_root = 1
