<#
.SYNOPSIS
    Build (and verify) the JARVIS Mark LVIII Android companion APK.

.DESCRIPTION
    Thin PowerShell wrapper around android/build_apk.py. Requires JDK 17+ and an
    Android SDK with platform android-36 and build-tools 36/37 (auto-detected).
    Extra arguments are forwarded to build_apk.py, e.g.:
        .\android\build_apk.ps1 -Output android\apk\JARVIS-Mark-LVIII-debug.apk
#>
param(
    [string] $Sdk,
    [string] $BuildTools,
    [string] $Platform,
    [string] $Keystore,
    [string] $Storepass = 'android',
    [string] $Keyalias = 'androiddebugkey',
    [string] $Keypass = 'android',
    [string] $Output,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]] $ExtraArgs
)

$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'build_apk.py'
$pyArgs = @($script)
if ($Sdk)        { $pyArgs += @('--sdk', $Sdk) }
if ($BuildTools) { $pyArgs += @('--build-tools', $BuildTools) }
if ($Platform)   { $pyArgs += @('--platform', $Platform) }
if ($Keystore)   { $pyArgs += @('--keystore', $Keystore) }
$pyArgs += @('--storepass', $Storepass, '--keyalias', $Keyalias, '--keypass', $Keypass)
if ($Output)     { $pyArgs += @('--output', $Output) }
$pyArgs += $ExtraArgs

python @pyArgs
if ($LASTEXITCODE -ne 0) {
    throw "APK build failed (exit code $LASTEXITCODE). See docs/ANDROID.md."
}
