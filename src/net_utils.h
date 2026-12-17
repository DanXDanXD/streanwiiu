#pragma once

#include <sys/types.h>
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <sys/socket.h>

#define NET_NO_DATA (-2)
#define NET_CLOSED  (-1)

// Le 1 byte sem bloquear.
// Retorna: 0..255 = byte lido, NET_NO_DATA = nada disponivel agora,
//          NET_CLOSED = conexao fechada ou erro.
static inline int32_t netCheckByte(const int sock) {
    unsigned char b = 0;
    const int ret   = recv(sock, &b, 1, MSG_DONTWAIT);
    if (ret == 1) {
        return b;
    }
    if (ret == 0) {
        return NET_CLOSED;
    }
    if (errno == EAGAIN || errno == EWOULDBLOCK) {
        return NET_NO_DATA;
    }
    return NET_CLOSED;
}

static inline bool netSendByte(const int sock, const unsigned char byte) {
    return send(sock, &byte, 1, 0) == 1;
}

// Envia em pedacos pequenos (o send() do wut pode falhar com buffers grandes em TCP).
static inline bool netSendAll(const int sock, const uint8_t *data, size_t length) {
    while (length > 0) {
        const size_t block = length < 16 ? length : 16;
        const int ret      = send(sock, data, block, 0);
        if (ret <= 0) {
            return false;
        }
        data += ret;
        length -= static_cast<size_t>(ret);
    }
    return true;
}
