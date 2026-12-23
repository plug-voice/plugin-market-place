#include <openssl/evp.h>
#include <openssl/rsa.h>
#include "devprov.h"

static int rsa_decrypt(EVP_PKEY *key, int padding,
                       const unsigned char *in, size_t inlen,
                       unsigned char *out, size_t *outlen)
{
    EVP_PKEY_CTX *ctx = EVP_PKEY_CTX_new(key, NULL);
    int ok;

    if (ctx == NULL)
        return 0;
    ok = EVP_PKEY_decrypt_init(ctx) > 0
        && EVP_PKEY_CTX_set_rsa_padding(ctx, padding) > 0
        && EVP_PKEY_decrypt(ctx, out, outlen, in, inlen) > 0;
    EVP_PKEY_CTX_free(ctx);
    return ok;
}

/*
 * サーバーが RSA（PKCS#1 v1.5）で包んだセッション鍵を取り出す。
 * 鍵の入れ替えの期間は、機器が新旧の秘密鍵を両方持っている。どちらで包まれたかは
 * わからないので、順に試し、復号が成功した鍵の番号を返す。どれでも失敗したら -1。
 */
int dp_unwrap_session_key(EVP_PKEY **keys, int nkeys,
                          const unsigned char *in, size_t inlen,
                          unsigned char *out, size_t *outlen)
{
    size_t cap = *outlen;
    int i;

    for (i = 0; i < nkeys; i++) {
        *outlen = cap;
        if (rsa_decrypt(keys[i], RSA_PKCS1_PADDING, in, inlen, out, outlen))
            return i;
    }
    return -1;
}

/* 設定ファイルの本体は、RSA-OAEP で包まれている。鍵は1つだけ。 */
int dp_unwrap_config_blob(EVP_PKEY *key,
                          const unsigned char *in, size_t inlen,
                          unsigned char *out, size_t *outlen)
{
    return rsa_decrypt(key, RSA_PKCS1_OAEP_PADDING, in, inlen, out, outlen);
}
