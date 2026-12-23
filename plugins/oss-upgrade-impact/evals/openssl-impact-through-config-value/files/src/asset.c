#include <string.h>
#include "tagger.h"

/* 製造番号から、資産タグの ID（16 進の文字列）を作る。成功したら 1。 */
int tg_asset_id(const struct tg_config *cfg, const char *serial,
                char id_hex[2 * TG_DIGEST_MAX + 1])
{
    static const char hex[] = "0123456789abcdef";
    unsigned char md[TG_DIGEST_MAX];
    unsigned int len = 0, i;

    if (!tg_digest(cfg->id_digest, (const unsigned char *)serial,
                   strlen(serial), md, &len))
        return 0;
    for (i = 0; i < len; i++) {
        id_hex[2 * i] = hex[md[i] >> 4];
        id_hex[2 * i + 1] = hex[md[i] & 0x0f];
    }
    id_hex[2 * len] = '\0';
    return 1;
}

/* ファームウェアのイメージが、期待するハッシュと一致するかを確かめる。 */
int tg_firmware_matches(const struct tg_config *cfg,
                        const unsigned char *image, size_t len,
                        const unsigned char *expected, size_t expected_len)
{
    unsigned char md[TG_DIGEST_MAX];
    unsigned int mdlen = 0;

    if (!tg_digest(cfg->fw_digest, image, len, md, &mdlen))
        return 0;
    return mdlen == expected_len && memcmp(md, expected, mdlen) == 0;
}
