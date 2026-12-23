#include "mirrorsync.h"

static size_t write_to_file(char *data, size_t size, size_t nmemb, void *userdata)
{
    return fwrite(data, size, nmemb, (FILE *)userdata);
}

/* 進み具合を、1 MiB ごとに標準エラーに出す。 */
static int report_progress(void *userdata, double dltotal, double dlnow,
                           double ultotal, double ulnow)
{
    double *last = userdata;
    (void)ultotal;
    (void)ulnow;
    if (dlnow - *last >= 1048576.0) {
        fprintf(stderr, "  %.0f / %.0f bytes\n", dlnow, dltotal);
        *last = dlnow;
    }
    return 0;
}

/* url を取ってきて out に書く。成功なら 0。expected_size には、サーバーが申告した大きさを入れる。 */
int ms_fetch(CURL *handle, const char *url, FILE *out, curl_off_t *expected_size)
{
    double last_reported = 0.0;
    CURLcode rc;

    curl_easy_setopt(handle, CURLOPT_URL, url);
    curl_easy_setopt(handle, CURLOPT_PROTOCOLS, CURLPROTO_HTTPS | CURLPROTO_FTPS);
    curl_easy_setopt(handle, CURLOPT_FOLLOWLOCATION, 1L);
    curl_easy_setopt(handle, CURLOPT_TIMEOUT, 3600L);
    curl_easy_setopt(handle, CURLOPT_FTP_RESPONSE_TIMEOUT, 60L);
    curl_easy_setopt(handle, CURLOPT_WRITEFUNCTION, write_to_file);
    curl_easy_setopt(handle, CURLOPT_WRITEDATA, out);
    curl_easy_setopt(handle, CURLOPT_NOPROGRESS, 0L);
    curl_easy_setopt(handle, CURLOPT_PROGRESSFUNCTION, report_progress);
    curl_easy_setopt(handle, CURLOPT_PROGRESSDATA, &last_reported);

    rc = curl_easy_perform(handle);
    if (rc != CURLE_OK) {
        fprintf(stderr, "fetch failed: %s: %s\n", url, curl_easy_strerror(rc));
        return -1;
    }
    curl_easy_getinfo(handle, CURLINFO_CONTENT_LENGTH_DOWNLOAD_T, expected_size);
    return 0;
}
