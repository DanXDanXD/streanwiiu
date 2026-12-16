#include "globals.h"
#include "stream_utils.h"

#include <gx2/enum.h>
#include <gx2/surface.h>
#include <wups.h>

// Chamada pelo jogo toda vez que ele envia um frame para a TV ou para o Gamepad.
DECL_FUNCTION(void, GX2CopyColorBufferToScanBuffer, GX2ColorBuffer *colorBuffer, GX2ScanTarget scan_target) {
    if (gEnabled && gAppForeground && colorBuffer != nullptr) {
        const GX2ScanTarget wanted = (gScreen == STREAMING_SCREEN_TV) ? GX2_SCAN_TARGET_TV : GX2_SCAN_TARGET_DRC;
        if (scan_target == wanted) {
            streamVideo(colorBuffer);
        }
    }
    real_GX2CopyColorBufferToScanBuffer(colorBuffer, scan_target);
}

WUPS_MUST_REPLACE(GX2CopyColorBufferToScanBuffer, WUPS_LOADER_LIBRARY_GX2, GX2CopyColorBufferToScanBuffer);
