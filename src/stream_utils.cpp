#include "stream_utils.h"
#include "EncodingHelper.h"
#include "diag.h"
#include "globals.h"
#include "logger.h"
#include "streaming.h"

#include <coreinit/cache.h>
#include <gx2/event.h>
#include <gx2/mem.h>
#include <gx2/surface.h>
#include <memory/mappedmemory.h>

#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <malloc.h>

// Qualidade JPEG atual (40..85). Ajustada automaticamente conforme os frames descartados.
int32_t curQuality = 50;

namespace {
    uint32_t sFrameCounter        = 0;
    uint32_t sFrameCounterSkipped = 0;

    constexpr int32_t MIN_QUALITY           = 40;
    constexpr int32_t MAX_QUALITY           = 85;
    constexpr int32_t STEP_QUALITY          = 1;
    constexpr int32_t MAX_FRAME_DROPS_QUALITY = 20; // acima disso (%), baixa a qualidade
    constexpr int32_t MIN_FRAME_DROPS_QUALITY = 95; // abaixo disso (%), sobe a qualidade

    // A memoria da imagem precisa ser acessivel pela GPU (GX2): no Aroma isso vem do
    // modulo de "mapped memory", nao do malloc do plugin.
    bool copyBuffer(const GX2ColorBuffer *sourceBuffer, GX2ColorBuffer *targetBuffer, const uint32_t targetWidth, const uint32_t targetHeight) {
        if (sourceBuffer == nullptr || targetBuffer == nullptr) {
            return false;
        }
        targetBuffer->surface.use       = static_cast<GX2SurfaceUse>(GX2_SURFACE_USE_COLOR_BUFFER | GX2_SURFACE_USE_TEXTURE);
        targetBuffer->surface.dim       = GX2_SURFACE_DIM_TEXTURE_2D;
        targetBuffer->surface.width     = targetWidth;
        targetBuffer->surface.height    = targetHeight;
        targetBuffer->surface.depth     = 1;
        targetBuffer->surface.mipLevels = 1;
        targetBuffer->surface.format    = GX2_SURFACE_FORMAT_UNORM_R8_G8_B8_A8;
        targetBuffer->surface.aa        = GX2_AA_MODE1X;
        targetBuffer->surface.tileMode  = GX2_TILE_MODE_LINEAR_ALIGNED;
        targetBuffer->viewMip           = 0;
        targetBuffer->viewFirstSlice    = 0;
        targetBuffer->viewNumSlices     = 1;

        GX2CalcSurfaceSizeAndAlignment(&targetBuffer->surface);
        GX2InitColorBufferRegs(targetBuffer);

        targetBuffer->surface.image = MEMAllocFromMappedMemoryForGX2Ex(targetBuffer->surface.imageSize, targetBuffer->surface.alignment);
        if (targetBuffer->surface.image == nullptr) {
            LOG_ERR("Failed to allocate %d bytes for the stream buffer", targetBuffer->surface.imageSize);
            return false;
        }

        GX2Invalidate(GX2_INVALIDATE_MODE_CPU, targetBuffer->surface.image, targetBuffer->surface.imageSize);
        if (sourceBuffer->surface.aa == GX2_AA_MODE1X) {
            // Sem AA basta o GX2CopySurface.
            GX2CopySurface(&sourceBuffer->surface,
                           sourceBuffer->viewMip,
                           sourceBuffer->viewFirstSlice,
                           &targetBuffer->surface, 0, 0);
        } else {
            // Com AA e preciso resolver o buffer antes.
            GX2Surface tempSurface = sourceBuffer->surface;
            tempSurface.aa         = GX2_AA_MODE1X;
            GX2CalcSurfaceSizeAndAlignment(&tempSurface);

            tempSurface.image = MEMAllocFromMappedMemoryForGX2Ex(tempSurface.imageSize, tempSurface.alignment);
            if (tempSurface.image == nullptr) {
                LOG_ERR("Failed to allocate %d bytes for resolving AA", tempSurface.imageSize);
                MEMFreeToMappedMemory(targetBuffer->surface.image);
                targetBuffer->surface.image = nullptr;
                return false;
            }
            GX2ResolveAAColorBuffer(sourceBuffer, &tempSurface, 0, 0);
            GX2CopySurface(&tempSurface, 0, 0, &targetBuffer->surface, 0, 0);

            // Sincroniza CPU e GPU antes de liberar o buffer temporario.
            GX2DrawDone();

            MEMFreeToMappedMemory(tempSurface.image);
            tempSurface.image = nullptr;
        }
        return true;
    }

    // Contabiliza o frame e, a cada ~60 frames, ajusta a qualidade JPEG pela taxa de descarte.
    void countFrame(const bool skipped) {
        sFrameCounter++;
        if (skipped) {
            sFrameCounterSkipped++;
        }
        if (sFrameCounter % 60 != 0) {
            return;
        }
        const int32_t ratio    = static_cast<int32_t>((100 * sFrameCounterSkipped) / sFrameCounter);
        const int32_t oldValue = curQuality;
        if (ratio > MAX_FRAME_DROPS_QUALITY) {
            curQuality -= (ratio - MAX_FRAME_DROPS_QUALITY);
        } else if (ratio < MIN_FRAME_DROPS_QUALITY) {
            curQuality += STEP_QUALITY;
        }
        if (curQuality < MIN_QUALITY) {
            curQuality = MIN_QUALITY;
        }
        if (curQuality > MAX_QUALITY) {
            curQuality = MAX_QUALITY;
        }
        LOG_INFO("Streaming at %d fps", static_cast<int>(sFrameCounter - sFrameCounterSkipped));
        sFrameCounter        = 0;
        sFrameCounterSkipped = 0;
        if (oldValue != curQuality) {
            LOG_INFO("Quality is now at %d%%", curQuality);
        }
    }
} // namespace

bool streamVideo(GX2ColorBuffer *srcBuffer) {
    if (srcBuffer == nullptr || !StreamingClientConnected()) {
        return false;
    }

    gDiag.srcWidthHeight = (srcBuffer->surface.width << 16) | (srcBuffer->surface.height & 0xFFFF);
    gDiag.srcFormat      = static_cast<uint32_t>(srcBuffer->surface.format);
    gDiag.srcAA          = static_cast<uint32_t>(srcBuffer->surface.aa);

    // Todos os encoders ocupados: nao vale a pena copiar o frame pela GPU so para descarta-lo.
    if (!StreamingEncoderAvailable()) {
        gDiag.framesSkippedBusy++;
        countFrame(true);
        return false;
    }

    auto *colorBuffer = static_cast<GX2ColorBuffer *>(memalign(0x40, sizeof(GX2ColorBuffer)));
    if (colorBuffer == nullptr) {
        gDiag.copyFailures++;
        LOG_ERR("Failed to allocate the color buffer");
        return false;
    }
    memset(colorBuffer, 0, sizeof(GX2ColorBuffer));

    uint32_t width  = 640 / 2;
    uint32_t height = 360 / 2;
    if (gResolution == STREAMING_RESOLUTION_480P) {
        width  = 854;
        height = 480;
    } else if (gResolution == STREAMING_RESOLUTION_360P) {
        width  = 640;
        height = 360;
    }

    if (!copyBuffer(srcBuffer, colorBuffer, width, height)) {
        gDiag.copyFailures++;
        EncodingHelper::freeFrame(colorBuffer);
        return false;
    }

    // Esvazia os caches de destino e espera a GPU terminar.
    GX2Invalidate(GX2_INVALIDATE_MODE_COLOR_BUFFER, colorBuffer->surface.image, colorBuffer->surface.imageSize);
    GX2DrawDone();

    DCFlushRange(colorBuffer, sizeof(GX2ColorBuffer));
    DCFlushRange(&(colorBuffer->surface), sizeof(GX2Surface));

    bool result = true;
    if (!StreamingQueueFrame(colorBuffer)) {
        // Nenhum encoder livre (corrida rara): descarta este frame.
        EncodingHelper::freeFrame(colorBuffer);
        result = false;
    } else {
        gDiag.framesQueued++;
    }
    countFrame(!result);
    return result;
}
