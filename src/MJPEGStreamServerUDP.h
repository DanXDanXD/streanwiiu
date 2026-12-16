#pragma once

#include "crc32.h"

#include <cstddef>
#include <cstdint>

// Envia JPEGs por UDP para o cliente (PC). Protocolo (big-endian), por frame:
//   [4 bytes CRC32 do JPEG][8 bytes tamanho][JPEG em pedacos de ate 1400 bytes]
// Cada item e enviado em datagramas separados (igual ao plugin original).
class MJPEGStreamServerUDP {
public:
    // ip: endereco IPv4 do cliente em ordem de rede (como vem do accept()).
    MJPEGStreamServerUDP(uint32_t ip, uint16_t port);
    ~MJPEGStreamServerUDP();

    bool isValid() const {
        return mSock >= 0;
    }

    bool sendJPEG(const uint8_t *buffer, uint64_t size);

private:
    bool sendData(const uint8_t *data, size_t length);

    int mSock = -1;
    crc32_t mCrc;
};
