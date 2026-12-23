#ifndef DEVPROV_H
#define DEVPROV_H

#include <stddef.h>
#include <openssl/bio.h>
#include <openssl/evp.h>
#include <openssl/x509.h>

/* csr.c */
X509_REQ *dp_make_csr(EVP_PKEY *device_key, const char *serial);
X509 *dp_make_selfsigned(EVP_PKEY *key, const char *serial, long days);

/* unwrap.c */
int dp_unwrap_session_key(EVP_PKEY **keys, int nkeys,
                          const unsigned char *in, size_t inlen,
                          unsigned char *out, size_t *outlen);
int dp_unwrap_config_blob(EVP_PKEY *key,
                          const unsigned char *in, size_t inlen,
                          unsigned char *out, size_t *outlen);

/* tls_diag.c */
enum dp_diag {
    DP_DIAG_UNKNOWN = 0,
    DP_DIAG_CIPHER_MISMATCH,
    DP_DIAG_CLIENT_CERT_REJECTED,
    DP_DIAG_SERVER_CERT_UNTRUSTED
};
enum dp_diag dp_classify_handshake_error(void);

/* bio_tap.c */
struct dp_tap_stats {
    unsigned long rx;
    unsigned long tx;
};
BIO *dp_tap_new(int fd, struct dp_tap_stats *stats);

#endif
