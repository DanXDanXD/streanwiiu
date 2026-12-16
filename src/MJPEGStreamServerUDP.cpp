#include "MJPEGStreamServerUDP.h"
#include "logger.h"

#include <sys/types.h>
#include <arpa/inet.h>
#include <cerrno>
#include <cstring>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

#define MAX_UDP_SIZE 0x578 // 1400 bytes por datagrama. O cliente depende deste valor.

MJPEGStreamServerUDP::MJPEGStreamServerUDP(const uint32_t ip, const uint16_t port) {
    crc32_init(&mCrc);

    mSock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (mSock < 0) {
        LOG_ERR("Failed to create UDP socket (errno %d)", errno);
        return;
    }

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family      = AF_INET;
    addr.sin_port        = htons(port);
    addr.sin_addr.s_addr = ip;

    if (connect(mSock, reinterpret_cast<struct sockaddr *>(&addr), sizeof(addr)) < 0) {
        LOG_ERR("Failed to connect UDP socket (errno %d)", errno);
        close(mSock);
        mSock = -1;
    }
}

MJPEGStreamServerUDP::~MJPEGStreamServerUDP() {
    if (mSock >= 0) {
        close(mSock);
        mSock = -1;
    }
}

bool MJPEGStreamServerUDP::sendJPEG(const uint8_t *buffer, const uint64_t size) {
    if (mSock < 0 || buffer == nullptr || size == 0) {
        return false;
    }
    // Os valores sao enviados em big-endian, que e a ordem nativa do Espresso (PowerPC).
    const uint32_t crcValue = crc32_crc(&mCrc, buffer, static_cast<size_t>(size));

    return sendData(reinterpret_cast<const uint8_t *>(&crcValue), sizeof(crcValue)) &&
           sendData(reinterpret_cast<const uint8_t *>(&size), sizeof(size)) &&
           sendData(buffer, static_cast<size_t>(size));
}

bool MJPEGStreamServerUDP::sendData(const uint8_t *data, size_t length) {
    while (length > 0) {
        const size_t block = length < MAX_UDP_SIZE ? length : MAX_UDP_SIZE;
        const int ret      = send(mSock, data, block, 0);
        if (ret < 0) {
            return false;
        }
        length -= static_cast<size_t>(ret);
        data += ret;
    }
    return true;
}
