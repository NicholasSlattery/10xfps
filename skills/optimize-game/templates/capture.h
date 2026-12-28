/* One writer, opened by the adapter with _wfopen(TENX_CAPTURE, L"ab").
 * Copy pointed-to inputs BEFORE the call. Serialize only defined bytes, never addresses.
 * Buffer samples off the hot path. Do not capture during timing runs. */
#pragma once
#include <stdint.h>
#include <stdio.h>

static int tenx_capture(FILE *file, const void *input, uint32_t n,
                        const void *result, uint32_t r, const void *writes, uint32_t w,
                        const void *effects, uint32_t e) {
    const uint32_t header[] = {n, r, w, e}; /* little endian on Windows */
    long pos = file ? ftell(file) : -1;
    uint64_t size = (uint64_t)n + r + w + e;
    if (pos < 0 || !size || size + sizeof header + pos > (64u << 20)) return 0;
    return fwrite(header, sizeof header, 1, file) == 1 &&
           (!n || fwrite(input, 1, n, file) == n) &&
           (!r || fwrite(result, 1, r, file) == r) &&
           (!w || fwrite(writes, 1, w, file) == w) &&
           (!e || fwrite(effects, 1, e, file) == e);
}
