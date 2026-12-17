#include "diag.h"
#include "globals.h"
#include "stream_utils.h"

#include <coreinit/time.h>
#include <gx2/enum.h>
#include <gx2/surface.h>
#include <wups.h>

namespace {
    OSTime sLastDrcFrame = 0;
    bool sSeenDrc        = false;

    bool wantsThisTarget(const GX2ScanTarget target) {
        switch (gScreen) {
            case STREAMING_SCREEN_TV:
                return target == GX2_SCAN_TARGET_TV;
            case STREAMING_SCREEN_AUTO: {
                if (target == GX2_SCAN_TARGET_DRC) {
                    return true;
                }
                // TV so quando o jogo nao desenha no Gamepad (ha mais de 1 segundo).
                return target == GX2_SCAN_TARGET_TV &&
                       (!sSeenDrc || (OSGetTime() - sLastDrcFrame) > static_cast<OSTime>(OSSecondsToTicks(1)));
            }
            case STREAMING_SCREEN_DRC:
            default:
                return target == GX2_SCAN_TARGET_DRC;
        }
    }
} // namespace

// Chamada pelo jogo toda vez que ele envia um frame para a TV ou para o Gamepad.
DECL_FUNCTION(void, GX2CopyColorBufferToScanBuffer, GX2ColorBuffer *colorBuffer, GX2ScanTarget scan_target) {
    if (scan_target == GX2_SCAN_TARGET_DRC) {
        gDiag.hookCallsDrc++;
        sLastDrcFrame = OSGetTime();
        sSeenDrc      = true;
    } else if (scan_target == GX2_SCAN_TARGET_TV) {
        gDiag.hookCallsTv++;
    }

    // Obs.: nao dependemos mais do estado "primeiro plano": um app em segundo plano
    // simplesmente nao desenha, e esse estado se mostrou pouco confiavel em jogos.
    if (gEnabled && colorBuffer != nullptr && wantsThisTarget(scan_target)) {
        streamVideo(colorBuffer);
    }
    real_GX2CopyColorBufferToScanBuffer(colorBuffer, scan_target);
}

WUPS_MUST_REPLACE(GX2CopyColorBufferToScanBuffer, WUPS_LOADER_LIBRARY_GX2, GX2CopyColorBufferToScanBuffer);
