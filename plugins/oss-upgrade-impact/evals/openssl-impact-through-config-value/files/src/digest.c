#include <openssl/evp.h>
#include "tagger.h"

/* 名前で指定されたハッシュを計算する。成功したら 1。 */
int tg_digest(const char *algorithm, const unsigned char *in, size_t inlen,
              unsigned char out[TG_DIGEST_MAX], unsigned int *outlen)
{
    const EVP_MD *md = EVP_get_digestbyname(algorithm);
    EVP_MD_CTX *ctx;
    int ok;

    if (md == NULL)
        return 0;
    ctx = EVP_MD_CTX_new();
    if (ctx == NULL)
        return 0;
    ok = EVP_DigestInit_ex(ctx, md, NULL)
        && EVP_DigestUpdate(ctx, in, inlen)
        && EVP_DigestFinal_ex(ctx, out, outlen);
    EVP_MD_CTX_free(ctx);
    return ok;
}
