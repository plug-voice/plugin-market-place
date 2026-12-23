#include <openssl/evp.h>
#include "mailgate.h"

/* 重複排除に使うメッセージ ID。SHAKE256 で 32 バイトを取り出す。 */
int mg_message_id(const unsigned char *msg, size_t len, unsigned char out[32])
{
    EVP_MD_CTX *ctx = EVP_MD_CTX_new();
    int ok;

    if (ctx == NULL)
        return 0;
    ok = EVP_DigestInit_ex(ctx, EVP_shake256(), NULL)
        && EVP_DigestUpdate(ctx, msg, len)
        && EVP_DigestFinalXOF(ctx, out, 32);
    EVP_MD_CTX_free(ctx);
    return ok;
}

/* 添付ファイルの照合に使うハッシュ。 */
int mg_content_hash(const unsigned char *msg, size_t len, unsigned char out[32])
{
    EVP_MD_CTX *ctx = EVP_MD_CTX_new();
    unsigned int outlen = 0;
    int ok;

    if (ctx == NULL)
        return 0;
    ok = EVP_DigestInit_ex(ctx, EVP_sha256(), NULL)
        && EVP_DigestUpdate(ctx, msg, len)
        && EVP_DigestFinal_ex(ctx, out, &outlen)
        && outlen == 32;
    EVP_MD_CTX_free(ctx);
    return ok;
}
