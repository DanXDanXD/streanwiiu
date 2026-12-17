#pragma once

#include "CThread.h"

#include <coreinit/messagequeue.h>
#include <gx2/surface.h>

// Thread que recebe frames capturados (GX2ColorBuffer), codifica em JPEG e envia.
class EncodingHelper final : public CThread {
public:
    EncodingHelper();
    ~EncodingHelper();

    // Enfileira um frame. Se retornar true, o EncodingHelper passa a ser dono do buffer.
    // Se retornar false (fila cheia), o chamador continua dono e deve liberar o buffer.
    bool queueFrame(GX2ColorBuffer *colorBuffer);

    // true se este encoder pode receber um frame agora (nao esta codificando nem com fila cheia).
    bool isIdle() const {
        return !mBusy;
    }

    // Libera o GX2ColorBuffer e a imagem (memoria mapeada para GX2).
    static void freeFrame(GX2ColorBuffer *colorBuffer);

private:
    void executeThread() override;

    static constexpr int QUEUE_SIZE = 1;
    OSMessageQueue mQueue;
    OSMessage mMessages[QUEUE_SIZE];
    volatile bool mExitRequested = false;
    volatile bool mBusy          = false;
};
