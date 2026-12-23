#include <openssl/cms.h>
#include <openssl/x509.h>
#include "mailgate.h"

/* 監査ログに、署名者の証明書の件名を残す。chain は1件以上ある前提。 */
static void audit_signer_chain(STACK_OF(X509) *chain)
{
    X509 *leaf = sk_X509_value(chain, 0);
    char *subject = X509_NAME_oneline(X509_get_subject_name(leaf), NULL, 0);

    /* 実際の製品では syslog に出す */
    OPENSSL_free(subject);
}

int mg_verify_message(CMS_ContentInfo *cms, BIO *content, X509_STORE *store,
                      STACK_OF(X509) *pinned_relay_certs)
{
    STACK_OF(X509) *embedded = CMS_get1_certs(cms);
    int ok;

    if (sk_X509_num(embedded) == 0) {
        /*
         * 旧リレーが中継したメッセージには、証明書が1つも入っていない。
         * その場合は、固定のリレー証明書だけで検証する。
         */
        sk_X509_free(embedded);
        ok = CMS_verify(cms, pinned_relay_certs, store, content, NULL,
                        CMS_NOINTERN);
        return ok == 1 ? MG_OK_PINNED : MG_FAIL;
    }

    ok = CMS_verify(cms, NULL, store, content, NULL, 0);
    if (ok == 1)
        audit_signer_chain(embedded);
    sk_X509_pop_free(embedded, X509_free);
    return ok == 1 ? MG_OK_EMBEDDED : MG_FAIL;
}
