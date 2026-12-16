#include "streaming.h"
#include "EncodingHelper.h"
#include "HeartBeatServer.h"
#include "StreamSink.h"
#include "globals.h"
#include "logger.h"

#include <coreinit/cache.h>
#include <coreinit/thread.h>
#include <coreinit/time.h>

#include <new>

namespace {
    HeartBeatServer *sHeartBeat  = nullptr;
    EncodingHelper *sEncoder     = nullptr;
    volatile bool sActive        = false;
} // namespace

void StreamingStart() {
    if (sActive) {
        return;
    }
    StreamSink::Init();
    sEncoder = new (std::nothrow) EncodingHelper();
    if (sEncoder == nullptr) {
        LOG_ERR("Failed to start the encoder thread");
        return;
    }
    sHeartBeat = new (std::nothrow) HeartBeatServer(HEARTBEAT_TCP_PORT);
    if (sHeartBeat == nullptr) {
        LOG_ERR("Failed to start the heartbeat server");
        delete sEncoder;
        sEncoder = nullptr;
        return;
    }
    sActive = true;
    OSMemoryBarrier();
    LOG_INFO("Streaming started");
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

    // 3) para o servidor (fecha o cliente e o UDP) e depois o encoder
    delete sHeartBeat;
    sHeartBeat = nullptr;
    delete sEncoder;
    sEncoder = nullptr;
    StreamSink::Shutdown();
    LOG_INFO("Streaming stopped");
}

bool StreamingClientConnected() {
    return sActive && sHeartBeat != nullptr && sHeartBeat->isConnected();
}

bool StreamingQueueFrame(GX2ColorBuffer *colorBuffer) {
    if (!sActive || sEncoder == nullptr) {
        return false;
    }
    return sEncoder->queueFrame(colorBuffer);
}
