#include "PocketRootFFmpegBackend.h"

#include <errno.h>
#include <math.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/error.h>
#include <libavutil/frame.h>
#include <libavutil/imgutils.h>
#include <libswscale/swscale.h>

struct PRFFmpegCancellation {
    atomic_bool cancelled;
};

typedef struct PRFFmpegExecution {
    PRFFmpegCancellation *cancellation;
    int64_t deadline_nanoseconds;
    bool timed_out;
} PRFFmpegExecution;

typedef struct PRFFmpegInput {
    int descriptor;
    int64_t offset;
    int64_t size;
    PRFFmpegExecution *execution;
} PRFFmpegInput;

static pthread_mutex_t process_lock = PTHREAD_MUTEX_INITIALIZER;
static const int64_t maximum_thumbnail_pixels = INT64_C(16000000);
static const int maximum_encoded_packet_bytes = 64 * 1024 * 1024;
static const int maximum_media_streams = 8;
static const int maximum_format_probe_bytes = 1024 * 1024;
static const unsigned int maximum_index_bytes_per_stream = 4 * 1024 * 1024;

static int64_t monotonic_nanoseconds(void) {
    struct timespec value;
    if (clock_gettime(CLOCK_MONOTONIC, &value) != 0) {
        return -1;
    }
    return (int64_t)value.tv_sec * INT64_C(1000000000) + value.tv_nsec;
}

static void set_diagnostic(char *buffer, size_t capacity, const char *value) {
    if (buffer == NULL || capacity == 0) {
        return;
    }
    (void)snprintf(buffer, (size_t)capacity, "%s", value);
}

static bool execution_interrupted(PRFFmpegExecution *execution) {
    if (execution->cancellation != NULL &&
        atomic_load_explicit(&execution->cancellation->cancelled, memory_order_relaxed)) {
        return true;
    }
    int64_t now = monotonic_nanoseconds();
    if (now < 0 || now >= execution->deadline_nanoseconds) {
        execution->timed_out = true;
        return true;
    }
    return false;
}

static int interrupt_callback(void *opaque) {
    return execution_interrupted((PRFFmpegExecution *)opaque) ? 1 : 0;
}

static int read_packet(void *opaque, uint8_t *buffer, int buffer_size) {
    PRFFmpegInput *input = (PRFFmpegInput *)opaque;
    if (buffer_size <= 0) {
        return AVERROR(EINVAL);
    }
    if (execution_interrupted(input->execution)) {
        return AVERROR_EXIT;
    }
    if (input->offset >= input->size) {
        return AVERROR_EOF;
    }
    int64_t remaining = input->size - input->offset;
    size_t count = (size_t)(remaining < buffer_size ? remaining : buffer_size);
    ssize_t result;
    do {
        result = pread(input->descriptor, buffer, count, input->offset);
    } while (result < 0 && errno == EINTR && !execution_interrupted(input->execution));
    if (result < 0) {
        return AVERROR(errno);
    }
    if (result == 0) {
        return AVERROR_EOF;
    }
    input->offset += result;
    return (int)result;
}

static int64_t seek_input(void *opaque, int64_t offset, int whence) {
    PRFFmpegInput *input = (PRFFmpegInput *)opaque;
    if (whence == AVSEEK_SIZE) {
        return input->size;
    }
    if (execution_interrupted(input->execution)) {
        return AVERROR_EXIT;
    }
    int base = whence & ~AVSEEK_FORCE;
    int64_t target;
    if (base == SEEK_SET) {
        target = offset;
    } else if (base == SEEK_CUR) {
        if ((offset > 0 && input->offset > INT64_MAX - offset) ||
            (offset < 0 && input->offset < INT64_MIN - offset)) {
            return AVERROR(EOVERFLOW);
        }
        target = input->offset + offset;
    } else if (base == SEEK_END) {
        if ((offset > 0 && input->size > INT64_MAX - offset) ||
            (offset < 0 && input->size < INT64_MIN - offset)) {
            return AVERROR(EOVERFLOW);
        }
        target = input->size + offset;
    } else {
        return AVERROR(EINVAL);
    }
    if (target < 0 || target > input->size) {
        return AVERROR(EINVAL);
    }
    input->offset = target;
    return target;
}

static PRFFmpegStatus interrupted_status(PRFFmpegExecution *execution) {
    if (execution->timed_out) {
        return PRFFmpegStatusTimedOut;
    }
    return PRFFmpegStatusCancelled;
}

static bool dimensions_exceed_policy(int width, int height) {
    if (width < 0 || height < 0 || (width == 0) != (height == 0)) {
        return true;
    }
    if (width == 0 && height == 0) {
        return false;
    }
    return width > 16384 || height > 16384 ||
        (int64_t)width * height > maximum_thumbnail_pixels;
}

static PRFFmpegStatus write_packet_bytes(
    int descriptor,
    const AVPacket *packet,
    uint64_t maximum_output_bytes,
    PRFFmpegExecution *execution
) {
    if (packet->size < 0 || (uint64_t)packet->size > maximum_output_bytes) {
        return PRFFmpegStatusOutputLimitExceeded;
    }
    size_t written = 0;
    while (written < (size_t)packet->size) {
        if (execution_interrupted(execution)) {
            return interrupted_status(execution);
        }
        ssize_t result = pwrite(
            descriptor,
            packet->data + written,
            (size_t)packet->size - written,
            (off_t)written
        );
        if (result < 0 && errno == EINTR) {
            continue;
        }
        if (result <= 0) {
            return PRFFmpegStatusOutputFailure;
        }
        written += (size_t)result;
    }
    if (ftruncate(descriptor, packet->size) != 0) {
        return PRFFmpegStatusOutputFailure;
    }
    return PRFFmpegStatusOK;
}

PRFFmpegCancellation *prffmpeg_cancellation_create(void) {
    PRFFmpegCancellation *value = calloc(1, sizeof(*value));
    if (value != NULL) {
        atomic_init(&value->cancelled, false);
    }
    return value;
}

void prffmpeg_cancellation_cancel(PRFFmpegCancellation *cancellation) {
    if (cancellation != NULL) {
        atomic_store_explicit(&cancellation->cancelled, true, memory_order_relaxed);
    }
}

void prffmpeg_cancellation_destroy(PRFFmpegCancellation *cancellation) {
    free(cancellation);
}

PRFFmpegStatus prffmpeg_extract_thumbnail(
    int input_fd,
    int output_fd,
    double position_seconds,
    PRFFmpegThumbnailFormat output_format,
    int64_t timeout_milliseconds,
    uint64_t maximum_output_bytes,
    PRFFmpegCancellation *cancellation,
    char *diagnostic_buffer,
    size_t diagnostic_buffer_capacity
) {
    PRFFmpegStatus status = PRFFmpegStatusInvalidArgument;
    AVFormatContext *format = NULL;
    AVIOContext *io = NULL;
    uint8_t *io_buffer = NULL;
    AVCodecContext *decoder = NULL;
    AVCodecContext *encoder = NULL;
    AVPacket *input_packet = NULL;
    AVPacket *output_packet = NULL;
    AVFrame *decoded = NULL;
    AVFrame *converted = NULL;
    struct SwsContext *scaler = NULL;
    struct stat input_stat;
    struct stat output_stat;
    bool locked = false;

    set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "invalid request");
    if (input_fd < 0 || output_fd < 0 || !isfinite(position_seconds) ||
        position_seconds < 0 || timeout_milliseconds <= 0 ||
        maximum_output_bytes == 0 ||
        (output_format != PRFFmpegThumbnailFormatJPEG &&
         output_format != PRFFmpegThumbnailFormatPNG) ||
        fstat(input_fd, &input_stat) != 0 || fstat(output_fd, &output_stat) != 0 ||
        !S_ISREG(input_stat.st_mode) || !S_ISREG(output_stat.st_mode) ||
        (input_stat.st_dev == output_stat.st_dev &&
         input_stat.st_ino == output_stat.st_ino) ||
        input_stat.st_size < 0 || output_stat.st_size != 0) {
        return status;
    }

    int64_t now = monotonic_nanoseconds();
    if (now < 0 || timeout_milliseconds > (INT64_MAX - now) / INT64_C(1000000)) {
        return status;
    }
    PRFFmpegExecution execution = {
        .cancellation = cancellation,
        .deadline_nanoseconds = now + timeout_milliseconds * INT64_C(1000000),
        .timed_out = false,
    };

    while (pthread_mutex_trylock(&process_lock) != 0) {
        if (execution_interrupted(&execution)) {
            set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "interrupted before execution");
            return interrupted_status(&execution);
        }
        struct timespec pause = {.tv_sec = 0, .tv_nsec = 1000000};
        (void)nanosleep(&pause, NULL);
    }
    locked = true;
    if (execution_interrupted(&execution)) {
        status = interrupted_status(&execution);
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "interrupted before input open");
        goto cleanup;
    }

    PRFFmpegInput input = {
        .descriptor = input_fd,
        .offset = 0,
        .size = input_stat.st_size,
        .execution = &execution,
    };
    io_buffer = av_malloc(32768);
    format = avformat_alloc_context();
    if (io_buffer == NULL || format == NULL) {
        status = PRFFmpegStatusInputFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "input allocation failed");
        goto cleanup;
    }
    io = avio_alloc_context(io_buffer, 32768, 0, &input, read_packet, NULL, seek_input);
    if (io == NULL) {
        status = PRFFmpegStatusInputFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "input IO allocation failed");
        goto cleanup;
    }
    io_buffer = NULL;
    io->max_packet_size = maximum_encoded_packet_bytes;
    format->pb = io;
    format->flags |= AVFMT_FLAG_CUSTOM_IO | AVFMT_FLAG_NOBUFFER;
    format->format_probesize = maximum_format_probe_bytes;
    format->max_streams = maximum_media_streams;
    format->max_index_size = maximum_index_bytes_per_stream;
    format->max_probe_packets = 64;
    format->interrupt_callback.callback = interrupt_callback;
    format->interrupt_callback.opaque = &execution;
    if (avformat_open_input(&format, NULL, NULL, NULL) < 0) {
        status = execution_interrupted(&execution)
            ? interrupted_status(&execution) : PRFFmpegStatusInputFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "media input could not be opened");
        goto cleanup;
    }

    int stream_index = av_find_best_stream(format, AVMEDIA_TYPE_VIDEO, -1, -1, NULL, 0);
    if (stream_index < 0) {
        status = PRFFmpegStatusDecodeFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "no video stream");
        goto cleanup;
    }
    AVStream *stream = format->streams[stream_index];
    for (unsigned int index = 0; index < format->nb_streams; index++) {
        if ((int)index != stream_index) {
            format->streams[index]->discard = AVDISCARD_ALL;
        }
    }
    if (dimensions_exceed_policy(stream->codecpar->width, stream->codecpar->height)) {
        status = PRFFmpegStatusDecodeFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "video dimensions exceed thumbnail policy");
        goto cleanup;
    }
    const AVCodec *decoder_codec = avcodec_find_decoder(stream->codecpar->codec_id);
    if (decoder_codec == NULL) {
        status = PRFFmpegStatusDecodeFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "video decoder unavailable");
        goto cleanup;
    }
    decoder = avcodec_alloc_context3(decoder_codec);
    if (decoder == NULL || avcodec_parameters_to_context(decoder, stream->codecpar) < 0) {
        status = PRFFmpegStatusDecodeFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "video decoder unavailable");
        goto cleanup;
    }
    decoder->max_pixels = maximum_thumbnail_pixels;
    if (execution_interrupted(&execution)) {
        status = interrupted_status(&execution);
        goto cleanup;
    }
    if (avcodec_open2(decoder, decoder_codec, NULL) < 0) {
        status = PRFFmpegStatusDecodeFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "video decoder unavailable");
        goto cleanup;
    }

    if (position_seconds > (double)INT64_MAX / AV_TIME_BASE) {
        status = PRFFmpegStatusInvalidArgument;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "thumbnail position is too large");
        goto cleanup;
    }
    int64_t target = av_rescale_q(
        (int64_t)(position_seconds * AV_TIME_BASE),
        AV_TIME_BASE_Q,
        stream->time_base
    );
    if (stream->start_time != AV_NOPTS_VALUE) {
        if ((stream->start_time > 0 && target > INT64_MAX - stream->start_time) ||
            (stream->start_time < 0 && target < INT64_MIN - stream->start_time)) {
            status = PRFFmpegStatusInvalidArgument;
            set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "thumbnail position overflows stream time");
            goto cleanup;
        }
        target += stream->start_time;
    }
    if (target > 0) {
        if (av_seek_frame(format, stream_index, target, AVSEEK_FLAG_BACKWARD) < 0) {
            status = execution_interrupted(&execution)
                ? interrupted_status(&execution) : PRFFmpegStatusDecodeFailure;
            set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "thumbnail seek failed");
            goto cleanup;
        }
        avcodec_flush_buffers(decoder);
    }
    input_packet = av_packet_alloc();
    decoded = av_frame_alloc();
    if (input_packet == NULL || decoded == NULL) {
        status = PRFFmpegStatusDecodeFailure;
        goto cleanup;
    }

    bool found_frame = false;
    while (!found_frame && av_read_frame(format, input_packet) >= 0) {
        if (execution_interrupted(&execution)) {
            status = interrupted_status(&execution);
            goto cleanup;
        }
        if (input_packet->size < 0 ||
            input_packet->size > maximum_encoded_packet_bytes) {
            status = PRFFmpegStatusDecodeFailure;
            set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "encoded packet exceeds thumbnail policy");
            goto cleanup;
        }
        if (input_packet->stream_index == stream_index &&
            avcodec_send_packet(decoder, input_packet) >= 0) {
            while (avcodec_receive_frame(decoder, decoded) >= 0) {
                if (execution_interrupted(&execution)) {
                    status = interrupted_status(&execution);
                    goto cleanup;
                }
                int64_t timestamp = decoded->best_effort_timestamp;
                if (timestamp == AV_NOPTS_VALUE || timestamp >= target) {
                    found_frame = true;
                    break;
                }
                av_frame_unref(decoded);
            }
        }
        av_packet_unref(input_packet);
    }
    if (!found_frame && execution_interrupted(&execution)) {
        status = interrupted_status(&execution);
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "thumbnail decode interrupted");
        goto cleanup;
    }
    if (!found_frame && avcodec_send_packet(decoder, NULL) >= 0) {
        while (avcodec_receive_frame(decoder, decoded) >= 0) {
            if (execution_interrupted(&execution)) {
                status = interrupted_status(&execution);
                goto cleanup;
            }
            int64_t timestamp = decoded->best_effort_timestamp;
            if (timestamp == AV_NOPTS_VALUE || timestamp >= target) {
                found_frame = true;
                break;
            }
            av_frame_unref(decoded);
        }
    }
    if (!found_frame) {
        status = execution_interrupted(&execution)
            ? interrupted_status(&execution) : PRFFmpegStatusDecodeFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "thumbnail frame unavailable");
        goto cleanup;
    }

    if (decoded->width == 0 || decoded->height == 0 ||
        dimensions_exceed_policy(decoded->width, decoded->height)) {
        status = PRFFmpegStatusDecodeFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "video dimensions exceed thumbnail policy");
        goto cleanup;
    }

    enum AVCodecID encoder_id = output_format == PRFFmpegThumbnailFormatPNG
        ? AV_CODEC_ID_PNG : AV_CODEC_ID_MJPEG;
    const AVCodec *encoder_codec = avcodec_find_encoder(encoder_id);
    if (encoder_codec == NULL) {
        status = PRFFmpegStatusEncodeFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "thumbnail encoder unavailable");
        goto cleanup;
    }
    encoder = avcodec_alloc_context3(encoder_codec);
    if (encoder == NULL) {
        status = PRFFmpegStatusEncodeFailure;
        goto cleanup;
    }
    encoder->width = decoded->width;
    encoder->height = decoded->height;
    encoder->time_base = (AVRational){1, 1};
    encoder->pix_fmt = output_format == PRFFmpegThumbnailFormatPNG
        ? AV_PIX_FMT_RGB24 : AV_PIX_FMT_YUVJ420P;
    if (avcodec_open2(encoder, encoder_codec, NULL) < 0) {
        status = PRFFmpegStatusEncodeFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "thumbnail encoder unavailable");
        goto cleanup;
    }

    converted = av_frame_alloc();
    if (converted == NULL) {
        status = PRFFmpegStatusEncodeFailure;
        goto cleanup;
    }
    converted->format = encoder->pix_fmt;
    converted->width = encoder->width;
    converted->height = encoder->height;
    if (av_frame_get_buffer(converted, 32) < 0) {
        status = PRFFmpegStatusEncodeFailure;
        goto cleanup;
    }
    if (execution_interrupted(&execution)) {
        status = interrupted_status(&execution);
        goto cleanup;
    }
    scaler = sws_getContext(
        decoded->width, decoded->height, decoded->format,
        converted->width, converted->height, converted->format,
        SWS_BILINEAR, NULL, NULL, NULL
    );
    if (scaler == NULL || sws_scale(
            scaler,
            (const uint8_t *const *)decoded->data,
            decoded->linesize,
            0,
            decoded->height,
            converted->data,
            converted->linesize
        ) <= 0) {
        status = PRFFmpegStatusEncodeFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "pixel conversion failed");
        goto cleanup;
    }
    if (execution_interrupted(&execution)) {
        status = interrupted_status(&execution);
        goto cleanup;
    }
    converted->pts = 0;
    output_packet = av_packet_alloc();
    if (output_packet == NULL) {
        status = PRFFmpegStatusEncodeFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "thumbnail encode failed");
        goto cleanup;
    }
    if (execution_interrupted(&execution)) {
        status = interrupted_status(&execution);
        goto cleanup;
    }
    if (avcodec_send_frame(encoder, converted) < 0 ||
        avcodec_receive_packet(encoder, output_packet) < 0) {
        status = PRFFmpegStatusEncodeFailure;
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "thumbnail encode failed");
        goto cleanup;
    }
    if (execution_interrupted(&execution)) {
        status = interrupted_status(&execution);
        goto cleanup;
    }
    status = write_packet_bytes(
        output_fd,
        output_packet,
        maximum_output_bytes,
        &execution
    );
    if (status == PRFFmpegStatusOK) {
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "thumbnail completed");
    } else if (status == PRFFmpegStatusOutputLimitExceeded) {
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "thumbnail exceeds output limit");
    } else {
        set_diagnostic(diagnostic_buffer, diagnostic_buffer_capacity, "thumbnail output failed");
    }

cleanup:
    av_packet_free(&output_packet);
    sws_freeContext(scaler);
    av_frame_free(&converted);
    av_frame_free(&decoded);
    av_packet_free(&input_packet);
    avcodec_free_context(&encoder);
    avcodec_free_context(&decoder);
    avformat_close_input(&format);
    if (io != NULL) {
        avio_context_free(&io);
    } else {
        av_free(io_buffer);
    }
    if (locked) {
        (void)pthread_mutex_unlock(&process_lock);
    }
    return status;
}
