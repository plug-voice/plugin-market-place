#ifndef FIELDLINK_LINK_H
#define FIELDLINK_LINK_H

#include <stddef.h>

typedef struct fl_link fl_link;

/* ca_file の CA で装置の証明書を確かめて、host:port に TLS でつなぐ。失敗なら NULL。 */
fl_link *fl_open(const char *ca_file, const char *host, const char *port);

/* 送った（受けた）バイト数を返す。失敗なら -1。 */
int fl_send(fl_link *link, const void *data, size_t len);
int fl_recv(fl_link *link, void *buf, size_t len);

void fl_close(fl_link *link);

/* 最後の失敗の理由。 */
const char *fl_last_error(void);

#endif
