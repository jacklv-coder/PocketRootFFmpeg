# FFmpeg Notice

This optional binary package uses FFmpeg 8.1.2, licensed under the GNU Lesser
General Public License (LGPL) version 2.1 or later. PocketRootFFmpeg builds FFmpeg
without GPL, nonfree, version-3-only, network, command-line, or external codec
library features.

The corresponding, verified FFmpeg source is included in
`Source/ffmpeg-source.tar.gz`. License texts and the downstream patch are
included beside it. The patch bounds encoded-packet allocation before demuxers
allocate their output packets. Exact and normalized configure arguments are in
`Metadata/`.
PocketRoot's MIT-licensed descriptor-only backend source and license are in
`Source/pocketroot-backend/`.

FFmpeg: https://ffmpeg.org/

This notice describes the reviewed package and is not legal advice.
