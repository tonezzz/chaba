# Dispatch outcome — phone-watchdog-termux-signature-recon (OPS-2916)

Read-only signature/provenance recon of `com.termux` on chaba-phone via
`ssh idc03` → `~/platform-tools/adb -s 100.92.65.6:5555`. No installs, no
service/watchdog changes, no pokes sent by this session, no phone files
edited; the two running controlled experiments were not touched. The APK
was streamed once through `adb exec-out cat` into an in-memory parser —
never written to disk on idc03 or the phone.

## VERDICT

**Installed `com.termux` is signed with the F-Droid Termux key.**
Termux:Widget may be installed ONLY from the F-Droid-signed APK
(signer cert DER sha256 `228fb2cf…`); the GitHub debug APK
(`b6da0148…`) will NOT match.

Evidence (two independent layers agree):

1. PackageManager: `signatures=PackageSignatures{4d81105 version:3,
   signatures:[7c3fcce], past signatures:[]}` — Android
   Signature.hashCode `7c3fcce` == spec's F-Droid `07c3fcce`
   (leading zero elided by dumpsys). GitHub-debug candidate
   `db86cf3c` absent.
2. Parsed the APK Signing Block of the installed `base.apk` directly:
   v2 (id `0x7109871a`) and v3 (id `0xf05368c0`) signer certificate DER
   sha256 = `228fb2cfe90831c1499ec3ccaf61e96e8e1ce70766b9474672ce427334d41c42`
   — byte-identical to the known F-Droid cert. A `verity` pair was also
   present; no other signers.

## Collected facts

`pm dump com.termux` (relevant lines, verbatim):

```
codePath=/data/app/~~5zOBaP2DIfTraW2yuVn61A==/com.termux-aHZVrRpBKx0ntNRZvP1Bxw==
versionCode=1002 minSdk=24 targetSdk=28
versionName=0.118.3
apkSigningVersion=3
timeStamp=2026-12-15 13:44:23
lastUpdateTime=2026-12-15 13:44:25
installerPackageName=null
installerPackageUid=-1
initiatingPackageName=com.android.shell
signatures=PackageSignatures{4d81105 version:3, signatures:[7c3fcce], past signatures:[]}
firstInstallTime=2026-12-15 13:44:12
```

- `pm path com.termux` → `package:/data/app/~~5zOBaP2DIfTraW2yuVn61A==/com.termux-aHZVrRpBKx0ntNRZvP1Bxw==/base.apk`
- On-device `sha256sum` of base.apk (readable, 113,880,067 bytes):
  `e6265a57eb5ca363808488e3b01955958bed93bc0c8a0d281849b363b11027ec`
- `pm list packages -f | grep com.termux`:
  - `com.termux` (above)
  - `com.termux.api` 0.53.0 vc1002 — `signatures:[7c3fcce]`, shell-installed 2026-12-15 15:07:43
  - `com.termux.boot` 0.7 vc7 — `signatures:[7c3fcce]` (v1 scheme), shell-installed 2026-12-15 15:08:41
  - `com.termux.widget` — NOT installed
- Install provenance: `installerPackageName=null` +
  `initiatingPackageName=com.android.shell` on all three → installed via
  `adb install` from a shell, not Play Store or F-Droid app. The signing
  key is nonetheless the F-Droid release key, i.e. the APK itself was a
  genuine F-Droid build.

## How the cert digest was obtained (no APK copied)

`adb exec-out cat <base.apk>` piped to `python3` on idc03; script read the
stream into memory (113 MB), located the EOCD (`PK\x05\x06`), walked back
24 bytes to the `APK Sig Block 42` footer, iterated length-prefixed
ID-value pairs, and for v2/v3 blocks parsed signers → signedData →
certificates (all length-prefixed uint32 LE), then SHA-256'd each cert
DER. Output: both schemes carry one signer, cert sha256
`228fb2cf…d41c42` (867-byte cert).

## spec_coverage

```yaml
spec_coverage:
  - item: "pm dump/dumpsys excerpts: versionCode/versionName, install/update times, installer/initiating fields, codePath, signatures lines"
    status: done
    note: "verbatim lines captured above; installerPackageName=null, initiatingPackageName=com.android.shell"
  - item: "pm path com.termux + sha256 of base APK if shell-readable; do not copy APK"
    status: done
    note: "sha256=e6265a57…27ec computed on-device via toybox sha256sum; APK never copied (streamed in-memory once for cert parse)"
  - item: "pm list packages -f | grep com.termux + list com.termux.* add-ons"
    status: done
    note: "com.termux.api 0.53.0 + com.termux.boot 0.7, both sig 7c3fcce; no com.termux.widget"
  - item: "report whether observed signature hash matches GitHub-debug or F-Droid known cert hashes"
    status: done
    note: "MATCHES F-Droid: hashCode 7c3fcce==07c3fcce AND cert DER sha256 228fb2cf…==F-Droid; GitHub-debug b6da0148… absent"
  - item: "no private keys/secrets printed; concise exact transcript"
    status: done
    note: "package metadata only; cert public keys are public by definition"
  - item: "end with comm beginning `no-op:`"
    status: done
    note: "posted to card comms"
```

Trail doc: `docs/ssot/jobs/infrastructure/2026-12-21-phone-termux-signature-recon.yml`

lessons:
  - dumpsys `signatures:[7c3fcce]` elides the leading zero of hashCode `07c3fcce` — compare after stripping leading zeros.
  - `installerPackageName=null` + `initiatingPackageName=com.android.shell` = `adb install` provenance; the APK's signing key still identifies its real build source (F-Droid here).
  - APK signer certs are recoverable read-only: `adb exec-out cat base.apk | python3` → parse `APK Sig Block 42` pairs (v2 `0x7109871a`, v3 `0xf05368c0`) before the Central Directory; no file copy needed.
  - On-device `sha256sum` (toybox) can read `/data/app/.../base.apk` as shell uid — simplest APK hash path.
