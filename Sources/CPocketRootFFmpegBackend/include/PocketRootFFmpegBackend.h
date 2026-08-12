#ifndef POCKETROOT_FFMPEG_BACKEND_H
#define POCKETROOT_FFMPEG_BACKEND_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#if defined(__GNUC__)
#define PRFFMPEG_API __attribute__((visibility("default")))
#else
#define PRFFMPEG_API
#endif

typedef struct PRFFmpegCancellation PRFFmpegCancellation;

typedef enum PRFFmpegThumbnailFormat {
    PRFFmpegThumbnailFormatJPEG = 1,
    PRFFmpegThumbnailFormatPNG = 2,
} PRFFmpegThumbnailFormat;

typedef enum PRFFmpegStatus {
    PRFFmpegStatusOK = 0,
    PRFFmpegStatusInvalidArgument = 1,
    PRFFmpegStatusCancelled = 2,
    PRFFmpegStatusTimedOut = 3,
    PRFFmpegStatusInputFailure = 4,
    PRFFmpegStatusDecodeFailure = 5,
    PRFFmpegStatusEncodeFailure = 6,
    PRFFmpegStatusOutputLimitExceeded = 7,
    PRFFmpegStatusOutputFailure = 8,
} PRFFmpegStatus;

PRFFMPEG_API PRFFmpegCancellation *prffmpeg_cancellation_create(void);
PRFFMPEG_API void prffmpeg_cancellation_cancel(PRFFmpegCancellation *cancellation);
/// Destroy only after the active extraction call using this token returns.
PRFFMPEG_API void prffmpeg_cancellation_destroy(PRFFmpegCancellation *cancellation);

/// Extract one still image using borrowed file descriptors.
///
/// The function never closes either descriptor and never opens a pathname or
/// network URL. `output_fd` must reference an empty writable regular file.
/// Calls are serialized process-wide because FFmpeg has process-global state.
/// Cancellation and timeout are cooperative boundaries checked before and
/// after FFmpeg operations and by demuxer I/O. A codec call already in progress
/// cannot be preempted, so hosts must also cancel work when leaving scope.
PRFFMPEG_API PRFFmpegStatus prffmpeg_extract_thumbnail(
    int input_fd,
    int output_fd,
    double position_seconds,
    PRFFmpegThumbnailFormat format,
    int64_t timeout_milliseconds,
    uint64_t maximum_output_bytes,
    PRFFmpegCancellation *cancellation,
    char *diagnostic_buffer,
    size_t diagnostic_buffer_capacity
);

#ifdef __cplusplus
}
#endif

#undef PRFFMPEG_API

#endif
