#include "EncodingHelper.h"
#include "JpegInformation.h"
#include "StreamSink.h"
#include "globals.h"
#include "logger.h"

#include <coreinit/cache.h>
#include <coreinit/thread.h>
#include <coreinit/time.h>
#include <gx2/surface.h>
#include <memory/mappedmemory.h>

#include <cstdlib>
#include <turbojpeg.h>

#ifndef TJFLAG_FASTDCT
#define TJFLAG_FASTDCT 2048
#endif

extern int32_t curQuality; // ajustada dinamicamente em stream_utils.cpp

namespace {
    int32_t encoderPriority() {
        switch (gEncoderPriority) {
            case STREAMING_PRIORITY_STREAM_FIRST:
                return 16;
            case STREAMING_PRIORITY_BALANCED:
                return 22;
            default:
                return 31;
        }
    }

    JpegInformation *convertToJpeg(uint8_t *sourceBuffer, const uint32_t width, const uint32_t height, const uint32_t pitch, const uint32_t format, const int quality) {
        if (sourceBuffer == nullptr) {
            return nullptr;
        }
        if (format != GX2_SURFACE_FORMAT_SRGB_R8_G8_B8_A8 && format != GX2_SURFACE_FORMAT_UNORM_R8_G8_B8_A8) {
            LOG_ERR("Surface format not supported: %d", format);
            return nullptr;
        }

        tjhandle handle = tjInitCompress();
        if (handle == nullptr) {
            LOG_ERR("Unable to init the TurboJPEG compressor: %s", tjGetErrorStr());
            return nullptr;
        }

        constexpr int nbands      = 4;
        constexpr int pixelFormat = TJPF_RGBA;
        constexpr int subsamp     = TJSAMP_411;
        unsigned char *jpegBuf    = nullptr;
        unsigned long jpegSize    = 0;

        const int result = tjCompress2(handle, sourceBuffer, static_cast<int>(width), static_cast<int>(pitch * nbands), static_cast<int>(height),
                                       pixelFormat, &jpegBuf, &jpegSize, subsamp, quality, TJFLAG_FASTDCT);
        if (result != 0) {
            LOG_ERR("TurboJPEG error: %s", tjGetErrorStr());
            tjDestroy(handle);
            return nullptr;
        }
        return new (std::nothrow) JpegInformation(handle, jpegBuf, jpegSize);
    }
} // namespace

EncodingHelper::EncodingHelper()
    : CThread(CThread::eAttributeAffCore0 | CThread::eAttributeAffCore2, encoderPriority(), 0x40000, nullptr, nullptr, "ScreenStreaming-Encoder") {
    OSInitMessageQueue(&mQueue, mMessages, QUEUE_SIZE);
    resumeThread();
}

EncodingHelper::~EncodingHelper() {
    mExitRequested = true;
    OSMemoryBarrier();
    shutdownThread();

    // Libera qualquer frame que ficou na fila.
    OSMessage message;
    while (OSReceiveMessage(&mQueue, &message, OS_MESSAGE_FLAGS_NONE)) {
        freeFrame(reinterpret_cast<GX2ColorBuffer *>(message.args[1]));
    }
}

bool EncodingHelper::queueFrame(GX2ColorBuffer *colorBuffer) {
    OSMessage message;
    message.message = reinterpret_cast<void *>(0x1337);
    message.args[1] = reinterpret_cast<uint32_t>(colorBuffer);
    mBusy           = true;
    OSMemoryBarrier();
    if (OSSendMessage(&mQueue, &message, OS_MESSAGE_FLAGS_NONE) == FALSE) {
        mBusy = false;
        return false;
    }
    return true;
}

void EncodingHelper::freeFrame(GX2ColorBuffer *colorBuffer) {
    if (colorBuffer == nullptr) {
        return;
    }
    if (colorBuffer->surface.image != nullptr) {
        MEMFreeToMappedMemory(colorBuffer->surface.image);
        colorBuffer->surface.image = nullptr;
    }
    free(colorBuffer);
}

void EncodingHelper::executeThread() {
    OSMessage message;
    while (true) {
        if (!OSReceiveMessage(&mQueue, &message, OS_MESSAGE_FLAGS_NONE)) {
            if (mExitRequested) {
                break;
            }
            OSSleepTicks(OSMillisecondsToTicks(1));
            continue;
        }
        DCFlushRange(&message, sizeof(OSMessage));

        auto *colorBuffer = reinterpret_cast<GX2ColorBuffer *>(message.args[1]);
        if (colorBuffer == nullptr) {
            continue;
        }

        if (!mExitRequested && StreamSink::IsConnected()) {
            JpegInformation *info = convertToJpeg(static_cast<uint8_t *>(colorBuffer->surface.image),
                                                  colorBuffer->surface.width, colorBuffer->surface.height,
                                                  colorBuffer->surface.pitch, colorBuffer->surface.format, curQuality);
            if (info != nullptr) {
                StreamSink::SendJPEG(info->getBuffer(), info->getSize());
                delete info;
            }
        }
        freeFrame(colorBuffer);
        mBusy = false;
        OSMemoryBarrier();
    }
}
