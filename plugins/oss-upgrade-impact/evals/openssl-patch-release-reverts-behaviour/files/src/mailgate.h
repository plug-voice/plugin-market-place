#ifndef MAILGATE_H
#define MAILGATE_H

#include <stddef.h>
#include <openssl/cms.h>
#include <openssl/ssl.h>
#include <openssl/x509.h>

#define MG_FAIL        0
#define MG_OK_EMBEDDED 1   /* 署名者の証明書がメッセージに入っていた */
#define MG_OK_PINNED   2   /* 旧リレー経由。固定の証明書で検証した */

int mg_verify_message(CMS_ContentInfo *cms, BIO *content, X509_STORE *store,
                      STACK_OF(X509) *pinned_relay_certs);

int mg_message_id(const unsigned char *msg, size_t len, unsigned char out[32]);
int mg_content_hash(const unsigned char *msg, size_t len, unsigned char out[32]);

int mg_session_is_fresh(const SSL_SESSION *s, long now, long max_age);

#endif
