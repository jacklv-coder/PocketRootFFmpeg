# Relinking and Rebuilding

`PocketRootFFmpeg.xcframework` contains statically linked FFmpeg libraries for
arm64 iOS devices and arm64 iOS Simulator. The corresponding source archive,
license texts, downstream patch, source pin, build profile, configure arguments,
Xcode version, and SDK versions are shipped in this delivery.
Machine-specific Xcode installation paths in the arguments and compiled FFmpeg
configuration string are represented as `/TOOLCHAIN` and `/SDKROOT` so an
equivalent toolchain can reproduce the same delivery from a different host.
The MIT-licensed PocketRoot descriptor backend source is also included under
`Source/pocketroot-backend/`.

To rebuild the FFmpeg slices with a compatible Xcode installation:

```sh
./Scripts/build-ios.sh /absolute/path/to/new/build-output
./Scripts/package-xcframework.sh \
  /absolute/path/to/new/build-output \
  /absolute/path/to/new/delivery
```

Applications that statically link this XCFramework remain responsible for
meeting LGPL relinking requirements for their own application object code and
distribution model. Consult qualified counsel for a production release.
