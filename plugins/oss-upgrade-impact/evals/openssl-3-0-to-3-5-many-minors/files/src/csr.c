#include <openssl/evp.h>
#include <openssl/x509.h>
#include "devprov.h"

static int set_subject(X509_NAME *name, const char *serial)
{
    return X509_NAME_add_entry_by_txt(name, "O", MBSTRING_ASC,
                                      (const unsigned char *)"Example Factory", -1, -1, 0)
        && X509_NAME_add_entry_by_txt(name, "CN", MBSTRING_ASC,
                                      (const unsigned char *)serial, -1, -1, 0);
}

/* 機器の鍵で CSR を作る。失敗したら NULL。 */
X509_REQ *dp_make_csr(EVP_PKEY *device_key, const char *serial)
{
    X509_REQ *req = X509_REQ_new();

    if (req == NULL)
        return NULL;
    if (!X509_REQ_set_version(req, 2L)
        || !set_subject(X509_REQ_get_subject_name(req), serial)
        || !X509_REQ_set_pubkey(req, device_key)
        || X509_REQ_sign(req, device_key, EVP_sha256()) <= 0) {
        X509_REQ_free(req);
        return NULL;
    }
    return req;
}

/* 初回起動用の自己署名証明書（X.509 v3）を作る。失敗したら NULL。 */
X509 *dp_make_selfsigned(EVP_PKEY *key, const char *serial, long days)
{
    X509 *crt = X509_new();

    if (crt == NULL)
        return NULL;
    if (!X509_set_version(crt, 2L)
        || !ASN1_INTEGER_set(X509_get_serialNumber(crt), 1)
        || !X509_gmtime_adj(X509_getm_notBefore(crt), 0)
        || !X509_gmtime_adj(X509_getm_notAfter(crt), days * 24 * 3600)
        || !set_subject(X509_get_subject_name(crt), serial)
        || !X509_set_issuer_name(crt, X509_get_subject_name(crt))
        || !X509_set_pubkey(crt, key)
        || X509_sign(crt, key, EVP_sha256()) <= 0) {
        X509_free(crt);
        return NULL;
    }
    return crt;
}
