#include <string.h>
#include <openssl/err.h>
#include "devprov.h"

/*
 * ハンドシェイクが失敗した理由を、現場の作業者向けの分類に直す。
 * 分類ごとに、画面に出す対処の手順が違う。
 */
enum dp_diag dp_classify_handshake_error(void)
{
    const char *reason = ERR_reason_error_string(ERR_peek_last_error());

    if (reason == NULL)
        return DP_DIAG_UNKNOWN;
    if (strstr(reason, "sslv3 alert handshake failure") != NULL)
        return DP_DIAG_CIPHER_MISMATCH;
    if (strstr(reason, "sslv3 alert bad certificate") != NULL)
        return DP_DIAG_CLIENT_CERT_REJECTED;
    if (strstr(reason, "certificate verify failed") != NULL)
        return DP_DIAG_SERVER_CERT_UNTRUSTED;
    return DP_DIAG_UNKNOWN;
}
