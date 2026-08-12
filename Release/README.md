# Binary release procedure

PocketRootFFmpeg binary releases are intentionally manual and fail closed.

1. Merge the complete candidate and record its 40-character commit in
   `iPhoneIntegration.json` as `testedCommit`.
2. Build that exact commit into a small host App and test JPEG and PNG
   thumbnails, cancellation, timeout, and output-limit behavior on a physical
   iPhone. Simulator results do not satisfy this gate. Record `deviceModel` as
   the hardware identifier reported by `sysctlbyname("hw.machine")` (for
   example, `iPhone18,1`), not the user-visible device name; Simulator values
   such as `arm64` and `x86_64` are rejected.
3. Change only `iPhoneIntegration.json`: set every check to `true`, add the
   device, iOS, Xcode, UTC test time, and the App-generated
   `deliveryManifestSHA256`, then set `status` to `passed`. Review and merge that
   evidence-only change.
4. Run Codex CR, create an annotated `vMAJOR.MINOR.PATCH` tag on the resulting
   main commit, and push the tag through the repository's SSH remote.
5. Run the Binary release workflow from the `main` branch at that exact commit
   with the tag value.

The workflow rejects non-`main` dispatches, lightweight or mismatched tags,
missing or incomplete physical-device evidence, and any implementation change
between the tested commit and the tagged evidence commit. Its `macos-26` runner
must also provide the exact Xcode version recorded by the physical-device host;
otherwise it fails before rebuilding. It then builds twice,
verifies complete delivery reproducibility, performs link tests, creates two
deterministic ZIPs, confirms the rebuilt delivery manifest is the one exercised
on the iPhone, compares the archives byte for byte, and publishes a new asset
and checksum without overwriting an existing release.
