#pragma once

#include <cstdint>

// Destino atual do video (um cliente por vez). Thread-safe: o encoder envia frames
// enquanto o servidor de heartbeat conecta/desconecta clientes em outra thread.
namespace StreamSink {
    void Init();
    void Shutdown();

    // ip em ordem de rede (sin_addr.s_addr do accept()).
    bool Connect(uint32_t ip);
    void Disconnect();

    bool IsConnected();
    bool SendJPEG(const uint8_t *buffer, uint64_t size);
} // namespace StreamSink
