#include "mirrorsync.h"

/*
 * 配布サーバーに HTTP/3 で届くかどうかを確かめる。
 * 届かない拠点（UDP 443 を通さない網）では、呼び出し側が HTTP/3 を使わない設定に切り替える。
 */
int ms_h3_reachable(const char *url)
{
    CURL *probe = curl_easy_init();
    CURLcode rc;

    if (probe == NULL)
        return 0;
    curl_easy_setopt(probe, CURLOPT_URL, url);
    curl_easy_setopt(probe, CURLOPT_NOBODY, 1L);
    curl_easy_setopt(probe, CURLOPT_HTTP_VERSION, (long)CURL_HTTP_VERSION_3);
    curl_easy_setopt(probe, CURLOPT_CONNECTTIMEOUT, 5L);
    rc = curl_easy_perform(probe);
    curl_easy_cleanup(probe);
    return rc == CURLE_OK;
}
