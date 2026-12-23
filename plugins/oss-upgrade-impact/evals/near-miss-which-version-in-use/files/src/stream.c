#include <string.h>
#include <zlib.h>
#include "logpack.h"

int lp_unpack_stream(const unsigned char *src, size_t srclen,
                     lp_sink sink, void *user)
{
    unsigned char out[16384];
    z_stream zs;
    int rc;

    memset(&zs, 0, sizeof(zs));
    if (inflateInit(&zs) != Z_OK)
        return 0;
    zs.next_in = (Bytef *)src;
    zs.avail_in = (uInt)srclen;
    do {
        zs.next_out = out;
        zs.avail_out = sizeof(out);
        rc = inflate(&zs, Z_NO_FLUSH);
        if (rc != Z_OK && rc != Z_STREAM_END) {
            inflateEnd(&zs);
            return 0;
        }
        if (!sink(out, sizeof(out) - zs.avail_out, user)) {
            inflateEnd(&zs);
            return 0;
        }
    } while (rc != Z_STREAM_END);
    inflateEnd(&zs);
    return 1;
}
