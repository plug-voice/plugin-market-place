#include <openssl/evp.h>
#include "mailgate.h"

static int digest(const EVP_MD *md, const unsigned char *msg, size_t len,
                  unsigned char out[32])
{
    EVP_MD_CTX *ctx = EVP_MD_CTX_new();
    unsigned int outlen = 0;
    int ok;

    if (ctx == NULL)
        return 0;
    ok = EVP_DigestInit_ex(ctx, md, NULL)
        && EVP_DigestUpdate(ctx, msg, len)
        && EVP_DigestFinal_ex(ctx, out, &outlen)
        && outlen == 32;
    EVP_MD_CTX_free(ctx);
    return ok;
}

/* 重複排除に使うメッセージ ID。SHAKE256 の既定の出力長（32 バイト）を使う。 */
int mg_message_id(const unsigned char *msg, size_t len, unsigned char out[32])
{
    return digest(EVP_shake256(), msg, len, out);
}

/* 添付ファイルの照合に使うハッシュ。 */
int mg_content_hash(const unsigned char *msg, size_t len, unsigned char out[32])
{
    return digest(EVP_sha256(), msg, len, out);
}
