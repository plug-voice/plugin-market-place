#include "link.h"

#include <stdio.h>
#include <stdlib.h>

#include <openssl/bio.h>
#include <openssl/err.h>
#include <openssl/ssl.h>
#include <openssl/x509_vfy.h>

struct fl_link {
    SSL_CTX *ctx;
    BIO *bio;
};

static char last_error[256];

static void remember_error(const char *what)
{
    unsigned long code = ERR_peek_last_error();

    if (code != 0)
        snprintf(last_error, sizeof last_error, "%s: %s", what, ERR_reason_error_string(code));
    else
        snprintf(last_error, sizeof last_error, "%s", what);
    ERR_clear_error();
}

const char *fl_last_error(void)
{
    return last_error;
}

static SSL_CTX *make_ctx(const char *ca_file)
{
    SSL_CTX *ctx = SSL_CTX_new(TLS_client_method());

    if (ctx == NULL)
        return NULL;
    /* FX-200 は TLS 1.2 までしか話せない。それより古い版では、つながない。 */
    if (!SSL_CTX_set_min_proto_version(ctx, TLS1_2_VERSION)
        || !SSL_CTX_load_verify_locations(ctx, ca_file, NULL)) {
        SSL_CTX_free(ctx);
        return NULL;
    }
    SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, NULL);
    return ctx;
}

fl_link *fl_open(const char *ca_file, const char *host, const char *port)
{
    fl_link *link = calloc(1, sizeof *link);
    SSL *ssl = NULL;

    if (link == NULL)
        return NULL;
    link->ctx = make_ctx(ca_file);
    if (link->ctx == NULL) {
        remember_error("TLS の設定に失敗");
        goto fail;
    }
    link->bio = BIO_new_ssl_connect(link->ctx);
    if (link->bio == NULL) {
        remember_error("接続の準備に失敗");
        goto fail;
    }
    BIO_get_ssl(link->bio, &ssl);
    BIO_set_conn_hostname(link->bio, host);
    BIO_set_conn_port(link->bio, port);
    if (!SSL_set_tlsext_host_name(ssl, host) || !SSL_set1_host(ssl, host)) {
        remember_error("ホスト名の設定に失敗");
        goto fail;
    }
    if (BIO_do_connect(link->bio) <= 0) {
        remember_error("装置につながらない");
        goto fail;
    }
    if (SSL_get_verify_result(ssl) != X509_V_OK) {
        remember_error("装置の証明書を確かめられない");
        goto fail;
    }
    return link;

fail:
    fl_close(link);
    return NULL;
}

int fl_send(fl_link *link, const void *data, size_t len)
{
    int n = BIO_write(link->bio, data, (int)len);

    if (n <= 0) {
        remember_error("送信に失敗");
        return -1;
    }
    return n;
}

int fl_recv(fl_link *link, void *buf, size_t len)
{
    int n = BIO_read(link->bio, buf, (int)len);

    if (n < 0) {
        remember_error("受信に失敗");
        return -1;
    }
    return n;
}

void fl_close(fl_link *link)
{
    if (link == NULL)
        return;
    BIO_free_all(link->bio);
    SSL_CTX_free(link->ctx);
    free(link);
}
