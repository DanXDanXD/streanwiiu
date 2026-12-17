#include "globals.h"
#include "diag.h"

bool gEnabled                  = DEFAULT_ENABLED;
uint32_t gScreen               = DEFAULT_SCREEN;
uint32_t gResolution           = DEFAULT_RESOLUTION;
uint32_t gEncoderThreads       = DEFAULT_ENCODER_THREADS;
uint32_t gEncoderPriority      = DEFAULT_ENCODER_PRIORITY;
volatile bool gAppForeground   = false;
StreamDiag gDiag               = {};
