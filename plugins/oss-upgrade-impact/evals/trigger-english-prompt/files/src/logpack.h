#ifndef LOGPACK_H
#define LOGPACK_H

#include <stddef.h>

/* 1件のログを圧縮する。戻り値は圧縮後の長さ。失敗したら 0。 */
size_t lp_pack(const unsigned char *src, size_t srclen,
               unsigned char *dst, size_t dstcap, unsigned long *crc_out);

/* 圧縮したログを展開し、CRC を確かめる。成功したら 1。 */
int lp_unpack(const unsigned char *src, size_t srclen,
              unsigned char *dst, size_t dstlen, unsigned long expected_crc);

/* 連続したログの流れを、少しずつ展開する。 */
typedef int (*lp_sink)(const unsigned char *chunk, size_t len, void *user);
int lp_unpack_stream(const unsigned char *src, size_t srclen,
                     lp_sink sink, void *user);

#endif
