#pragma once

#include <gx2/surface.h>

// Copia (e redimensiona) o frame atual do jogo. Chamado pelo hook do GX2.
bool streamVideo(GX2ColorBuffer *srcBuffer);
