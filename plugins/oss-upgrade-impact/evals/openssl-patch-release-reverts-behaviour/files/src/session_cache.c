#include <time.h>
#include <openssl/ssl.h>
#include "mailgate.h"

/* 上流の MTA との TLS セッションを再利用してよいかを決める。 */
int mg_session_is_fresh(const SSL_SESSION *s, long now, long max_age)
{
    time_t created = SSL_SESSION_get_time_ex(s);
    long timeout = SSL_SESSION_get_timeout(s);

    if (now - (long)created > max_age)
        return 0;
    return now - (long)created < timeout;
}
