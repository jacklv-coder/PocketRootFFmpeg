# Physical-iPhone release integration host

This internal UIKit App exercises the exact native delivery that is eligible
for a PocketRootFFmpeg binary release. It is a release test tool, not a public
PocketRoot example or a supported SDK integration surface.

## Prepare

From a clean candidate commit, build and package one audited delivery, then
prepare the ignored local project inputs:

```sh
./Scripts/build-ios.sh /absolute/path/to/new/build
./Scripts/package-xcframework.sh \
  /absolute/path/to/new/build \
  /absolute/path/to/new/delivery
./Scripts/prepare-iphone-integration-host.sh \
  /absolute/path/to/new/delivery
open Tests/iPhoneIntegrationHost/PocketRootFFmpegIntegrationHost.xcodeproj
```

Set `POCKETROOT_DEVELOPMENT_TEAM` when preparing if automatic signing needs a
specific Apple team. The generated `Local.xcconfig` and copied XCFramework are
ignored by Git. The script refuses to overwrite a previously prepared binary so
that candidates cannot be changed accidentally; remove `Vendor/` and
`Local.xcconfig` deliberately before preparing another commit.

## Run

Select the `PocketRootFFmpegIntegrationHost` scheme and a physical iPhone. The
App creates its own H.264/MP4 fixture and runs these release checks:

- JPEG thumbnail extraction and image decoding;
- PNG thumbnail extraction and image decoding;
- pre-start cancellation;
- a one-millisecond cooperative timeout while decoding;
- a one-byte output limit.

The same screen may run on Apple Silicon Simulator as a functional precheck,
but its evidence remains `pending`. Only a hardware identifier matching
`iPhone<number>,<number>` can produce `passed` evidence. Copy the JSON from the
App and review its candidate commit, delivery-manifest checksum, device, iOS,
Xcode, timestamp, and five checks before updating
`Release/iPhoneIntegration.json`.

The reviewed Simulator slice is arm64-only, so this host intentionally does not
build for Intel/x86_64 Simulator destinations.
