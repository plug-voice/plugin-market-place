#include <openssl/bio.h>
#include "devprov.h"

/*
 * 送受信のバイト数を数えるソケット BIO。
 * 読み書きそのものは OpenSSL のソケット BIO の関数を借り、数だけを自前で足す。
 * 数を入れる場所（stats）は、BIO の data に置く。
 */

static int (*sock_write)(BIO *, const char *, int);
static int (*sock_read)(BIO *, char *, int);
static BIO_METHOD *tap_method;

static int tap_write(BIO *b, const char *buf, int len)
{
    struct dp_tap_stats *stats = BIO_get_data(b);
    int n = sock_write(b, buf, len);

    if (n > 0)
        stats->tx += (unsigned long)n;
    return n;
}

static int tap_read(BIO *b, char *buf, int len)
{
    struct dp_tap_stats *stats = BIO_get_data(b);
    int n = sock_read(b, buf, len);

    if (n > 0)
        stats->rx += (unsigned long)n;
    return n;
}

static BIO_METHOD *get_tap_method(void)
{
    const BIO_METHOD *sock = BIO_s_socket();

    if (tap_method != NULL)
        return tap_method;
    tap_method = BIO_meth_new(BIO_get_new_index() | BIO_TYPE_SOURCE_SINK
                              | BIO_TYPE_DESCRIPTOR, "counting socket");
    if (tap_method == NULL)
        return NULL;
    sock_write = BIO_meth_get_write(sock);
    sock_read = BIO_meth_get_read(sock);
    BIO_meth_set_write(tap_method, tap_write);
    BIO_meth_set_read(tap_method, tap_read);
    BIO_meth_set_ctrl(tap_method, BIO_meth_get_ctrl(sock));
    BIO_meth_set_create(tap_method, BIO_meth_get_create(sock));
    BIO_meth_set_destroy(tap_method, BIO_meth_get_destroy(sock));
    return tap_method;
}

BIO *dp_tap_new(int fd, struct dp_tap_stats *stats)
{
    BIO_METHOD *m = get_tap_method();
    BIO *b = m != NULL ? BIO_new(m) : NULL;

    if (b == NULL)
        return NULL;
    BIO_set_fd(b, fd, BIO_NOCLOSE);
    BIO_set_data(b, stats);
    return b;
}
