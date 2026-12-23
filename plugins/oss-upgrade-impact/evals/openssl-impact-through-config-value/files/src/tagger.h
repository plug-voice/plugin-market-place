#ifndef TAGGER_H
#define TAGGER_H

#include <stddef.h>

#define TG_DIGEST_MAX 64

struct tg_config {
    char id_digest[32];
    char fw_digest[32];
    int tag_ttl_days;
};

/* config.c */
int tg_config_load(const char *path, struct tg_config *cfg);

/* digest.c */
int tg_digest(const char *algorithm, const unsigned char *in, size_t inlen,
              unsigned char out[TG_DIGEST_MAX], unsigned int *outlen);

/* asset.c */
int tg_asset_id(const struct tg_config *cfg, const char *serial,
                char id_hex[2 * TG_DIGEST_MAX + 1]);
int tg_firmware_matches(const struct tg_config *cfg,
                        const unsigned char *image, size_t len,
                        const unsigned char *expected, size_t expected_len);

#endif
