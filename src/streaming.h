#pragma once

#include <gx2/surface.h>

// Ciclo de vida: StreamingStart() em ON_APPLICATION_START, StreamingStop() em ON_APPLICATION_ENDS.
void StreamingStart();
void StreamingStop();

bool StreamingClientConnected();

// Ver EncodingHelper::queueFrame
bool StreamingQueueFrame(GX2ColorBuffer *colorBuffer);
