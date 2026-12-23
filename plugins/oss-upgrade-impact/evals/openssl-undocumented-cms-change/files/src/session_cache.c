#include <openssl/ssl.h>
#include "mailgate.h"

/* 上流の MTA との TLS セッションを再利用してよいかを決める。 */
int mg_session_is_fresh(const SSL_SESSION *s, long now, long max_age)
{
    long created = SSL_SESSION_get_time(s);
    long timeout = SSL_SESSION_get_timeout(s);

    if (now - created > max_age)
        return 0;
    return now - created < timeout;
}
