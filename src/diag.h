#pragma once

#include <stdint.h>

// Contadores de diagnostico. O app de PC pede estes valores pelo heartbeat (byte 0x17)
// e usa para explicar na tela por que nao ha imagem.
struct StreamDiag {
    uint32_t hookCallsDrc;     // vezes que o jogo enviou um frame ao Gamepad
    uint32_t hookCallsTv;      // idem para a TV
    uint32_t framesQueued;     // frames capturados e enviados ao encoder
    uint32_t framesSkippedBusy; // frames pulados porque o encoder estava ocupado
    uint32_t copyFailures;     // falhas ao copiar/alocar o frame
    uint32_t srcWidthHeight;   // (largura << 16) | altura do ultimo frame de origem
    uint32_t srcFormat;        // GX2SurfaceFormat do ultimo frame de origem
    uint32_t srcAA;            // GX2AAMode do ultimo frame de origem
};

extern StreamDiag gDiag;

#define DIAG_WORDS 10
#define DIAG_MAGIC 5 // versao do formato (v0.5)

// Preenche DIAG_WORDS palavras de 32 bits (ordem nativa = big-endian no Wii U).
void StreamingFillDiag(uint32_t *out);
