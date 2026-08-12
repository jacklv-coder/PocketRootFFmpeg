# PocketRootFFmpeg

Audited, opt-in native FFmpeg delivery for PocketRoot on iOS.

This repository is intentionally separate from PocketRoot's default Swift
package and Alpine RootFS. Importing PocketRoot does not add FFmpeg, codecs,
network protocols, or media binaries to an App. This repository is not yet a
released binary dependency; the first candidate is `v0.1.0`.

## Verified source

The first delivery gate pins and verifies the upstream source from FFmpeg's
canonical Git repository, with FFmpeg's official GitHub mirror used only as a
transport fallback when the canonical endpoint is unavailable:

- FFmpeg `n8.1.2`, annotated tag object
  `1c2c67c0b9f7f66ab32c19dcf7f227bcd290aa4c`;
- commit `38b88335f99e76ed89ff3c93f877fdefce736c13` and tree
  `1a0883de7a83dc0b87d0fd89c145a7b4553f1563`;
- signed tag fingerprint
  `DD1E C9E8 DE08 5C62 9B3E 1846 B18E 8928 B394 8D64`;
- deterministic `git archive` SHA-256 recorded in
  `Manifests/ffmpeg-source.json`.

Both remotes must yield those same pinned Git objects. The vendored key,
signature, object graph, and deterministic source archive are verified after
fetching, so the fallback does not relax the source identity gate.

Run the verifier on a machine with Git, GnuPG, and Python 3:

```sh
./Scripts/verify-source-pin.sh
```

Or materialize the verified source into a new absolute directory:

```sh
./Scripts/fetch-source.sh /absolute/path/to/ffmpeg-source
```

The script refuses an existing destination, imports only the repository-owned
public key into a temporary keyring, verifies its exact fingerprint, verifies
the annotated tag signature and object graph, then checks a deterministic
source archive before extracting it.

## Deterministic iOS slices

On macOS with Xcode 16 or newer, build both reviewed arm64 slices into a new
absolute directory:

```sh
./Scripts/build-ios.sh /absolute/path/to/new/build-output
```

The public build entry point always fetches and verifies the signed source pin
before compiling. It produces separate `iphoneos` and `iphonesimulator`
installation trees plus the exact configure arguments with machine-specific
Xcode paths represented as `/TOOLCHAIN` and `/SDKROOT`, resolved component
headers, Xcode version, SDK build versions, and source/profile manifests used
for the build. It also records a separately rendered normalized argument set
for cross-machine comparison. Ambient compiler, linker, include, package-discovery, and deployment
flags are cleared; `DEVELOPER_DIR` may select Xcode, and
`POCKETROOT_FFMPEG_BUILD_JOBS` may only control parallelism.

The profile is fail-closed: configure starts from `--disable-everything` and
`--disable-autodetect`, enables only reviewed codecs, containers, filters,
local `file`/`pipe` protocols, system zlib, and Apple VideoToolbox, and then
audits the complete resolved component set. Network, command-line programs,
avdevice, GPL, version-3-only, nonfree, shared libraries, and external codec
libraries remain disabled. The PocketRoot backend does not replace FFmpeg's
process-global log callback; its own API returns only a bounded operation
diagnostic without file paths or media metadata.

The descriptor backend currently exposes opt-in JPEG/PNG thumbnail extraction.
It uses bounded format probing, stream and index limits, skips FFmpeg's deep
stream-info probe, and applies a reviewed downstream allocation guard before
demuxers allocate encoded packets. It also rejects oversized media dimensions
and encoded packets after demuxing as defense in depth.
Cancellation and timeout are cooperative: demuxer I/O and operation boundaries
stop promptly, but an FFmpeg codec call already in progress cannot be preempted
inside the host process.

## XCFramework and compliance delivery

Package a completed build into an opt-in static XCFramework with its evidence:

```sh
./Scripts/package-xcframework.sh \
  /absolute/path/to/build-output \
  /absolute/path/to/new/delivery
```

The delivery includes separate arm64 iOS and Simulator variants, public FFmpeg
headers, the corresponding verified source archive, LGPL license texts, a
reviewed downstream patch, exact build metadata, SPDX 2.3 SBOM, binary audit, and
SHA-256 manifest. `verify-reproducibility.sh` compares the complete manifest of
two independently produced deliveries.

This package helps hosts satisfy source and build disclosure requirements, but
a host that statically links it is responsible for the LGPL relinking path for
its own app object code and distribution model. This is not legal advice.

## Delivery boundary

The first binary profile is LGPL-only, local-file/pipe-only, arm64 for
iPhone/iPad and Apple Silicon Simulator, with VideoToolbox enabled and no LAME,
GPL, nonfree, network, CLI, or guest/iSH offload. Deterministic slice builds and
local XCFramework packaging are available. No binary release is published until
reproducibility and iPhone integration tests also pass.

`Release/iPhoneIntegration.json` is the fail-closed publication gate. It remains
`pending` until the exact candidate commit passes JPEG/PNG extraction,
cancellation, timeout, and output-limit checks on a physical iPhone. Only then
may an annotated `v0.1.0` tag be created and the manual Binary release workflow
run. The internal
[`Tests/iPhoneIntegrationHost`](Tests/iPhoneIntegrationHost/README.md) App
generates the fixture, runs all five checks, and emits candidate-bound evidence;
it is a release tool rather than another public SDK Demo. The release workflow
requires the tag to resolve to its checked-out commit, checks
that the tested commit is an ancestor and that only the evidence file changed
after testing, independently rebuilds and compares two complete deliveries,
creates byte-identical deterministic ZIP archives, and refuses to overwrite an
existing GitHub Release.

The MIT license in this repository covers PocketRoot-authored scripts and
wrappers. FFmpeg remains under its upstream licenses; fetching source does not
relicense it.
