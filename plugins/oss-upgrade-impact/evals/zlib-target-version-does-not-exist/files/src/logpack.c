#include <zlib.h>
#include "logpack.h"

size_t lp_pack(const unsigned char *src, size_t srclen,
               unsigned char *dst, size_t dstcap, unsigned long *crc_out)
{
    uLongf dstlen = (uLongf)dstcap;

    if (dstcap < compressBound((uLong)srclen))
        return 0;
    if (compress2(dst, &dstlen, src, (uLong)srclen, Z_BEST_SPEED) != Z_OK)
        return 0;
    *crc_out = crc32(crc32(0L, Z_NULL, 0), src, (uInt)srclen);
    return (size_t)dstlen;
}

int lp_unpack(const unsigned char *src, size_t srclen,
              unsigned char *dst, size_t dstlen, unsigned long expected_crc)
{
    uLongf outlen = (uLongf)dstlen;

    if (uncompress(dst, &outlen, src, (uLong)srclen) != Z_OK)
        return 0;
    if (outlen != dstlen)
        return 0;
    return crc32(crc32(0L, Z_NULL, 0), dst, (uInt)dstlen) == expected_crc;
}
