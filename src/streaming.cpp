#include "streaming.h"
#include "EncodingHelper.h"
#include "HeartBeatServer.h"
#include "StreamSink.h"
#include "diag.h"
#include "globals.h"
#include "logger.h"

#include <coreinit/cache.h>
#include <coreinit/thread.h>
#include <coreinit/time.h>

#include <new>

namespace {
    HeartBeatServer *sHeartBeat                       = nullptr;
    EncodingHelper *sEncoders[MAX_ENCODER_THREADS]    = {};
    uint32_t sEncoderCount                            = 0;
    volatile bool sActive                             = false;

    void deleteEncoders() {
        for (uint32_t i = 0; i < MAX_ENCODER_THREADS; i++) {
            delete sEncoders[i];
            sEncoders[i] = nullptr;
        }
        sEncoderCount = 0;
    }
} // namespace

void StreamingStart() {
    if (sActive) {
        return;
    }
    StreamSink::Init();

    uint32_t wanted = gEncoderThreads;
    if (wanted < 1) {
        wanted = 1;
    }
    if (wanted > MAX_ENCODER_THREADS) {
        wanted = MAX_ENCODER_THREADS;
    }
    for (uint32_t i = 0; i < wanted; i++) {
        sEncoders[i] = new (std::nothrow) EncodingHelper();
        if (sEncoders[i] == nullptr) {
            break;
        }
        sEncoderCount++;
    }
    if (sEncoderCount == 0) {
        LOG_ERR("Failed to start the encoder thread");
        return;
    }
    sHeartBeat = new (std::nothrow) HeartBeatServer(HEARTBEAT_TCP_PORT);
    if (sHeartBeat == nullptr) {
        LOG_ERR("Failed to start the heartbeat server");
        deleteEncoders();
        return;
    }
    sActive = true;
    OSMemoryBarrier();
    LOG_INFO("Streaming started with %d encoder thread(s)", static_cast<int>(sEncoderCount));
}

void StreamingStop() {
    if (!sActive) {
        return;
    }
    // 1) o hook do GX2 para de enfileirar frames
    sActive = false;
    OSMemoryBarrier();
    // 2) da tempo de qualquer chamada do hook que ja estava em andamento terminar
    OSSleepTicks(OSMillisecondsToTicks(100));

    // 3) para o servidor (fecha o cliente e o UDP) e depois os encoders
    delete sHeartBeat;
    sHeartBeat = nullptr;
    deleteEncoders();
    StreamSink::Shutdown();
    LOG_INFO("Streaming stopped");
}

bool StreamingClientConnected() {
    return sActive && sHeartBeat != nullptr && sHeartBeat->isConnected();
}

bool StreamingEncoderAvailable() {
    if (!sActive) {
        return false;
    }
    for (uint32_t i = 0; i < sEncoderCount; i++) {
        if (sEncoders[i] != nullptr && sEncoders[i]->isIdle()) {
            return true;
        }
    }
    return false;
}

bool StreamingQueueFrame(GX2ColorBuffer *colorBuffer) {
    if (!sActive) {
        return false;
    }
    for (uint32_t i = 0; i < sEncoderCount; i++) {
        if (sEncoders[i] != nullptr && sEncoders[i]->isIdle() && sEncoders[i]->queueFrame(colorBuffer)) {
            return true;
        }
    }
    return false;
}

void StreamingFillDiag(uint32_t *out) {
    uint32_t flags = 0;
    if (gEnabled) {
        flags |= 1u << 0;
    }
    if (gAppForeground) {
        flags |= 1u << 1;
    }
    if (sActive) {
        flags |= 1u << 2;
    }
    out[0] = DIAG_MAGIC;
    out[1] = flags;
    out[2] = gDiag.hookCallsDrc;
    out[3] = gDiag.hookCallsTv;
    out[4] = gDiag.framesQueued;
    out[5] = gDiag.framesSkippedBusy;
    out[6] = gDiag.copyFailures;
    out[7] = gDiag.srcWidthHeight;
    out[8] = gDiag.srcFormat;
    extern int32_t curQuality;
    out[9] = (gDiag.srcAA & 0xFF) | ((static_cast<uint32_t>(curQuality) & 0xFF) << 8) |
             ((gScreen & 0xF) << 16) | ((gResolution & 0xF) << 20) | ((sEncoderCount & 0xF) << 24) |
             ((gEncoderPriority & 0xF) << 28);
}
