// Host check: the firmware's binary16 helpers and reference FFT must match
// fft_golden.py bit for bit. Driven by run_host_test.py, which writes the
// vectors from Python and compiles this file with g++.
//
//   usage: test_fft_ref <half_vectors.txt> <fft_vectors.txt>
#include <cstdio>
#include <cstdlib>
#include <vector>

#include "fft_ref.h"
#include "half.h"

static int check_half(const char *path) {
    FILE *f = std::fopen(path, "r");
    if (!f) {
        std::perror(path);
        return 1;
    }
    unsigned fbits, hbits;
    long checked = 0, bad = 0;
    while (std::fscanf(f, "%x %x", &fbits, &hbits) == 2) {
        const uint16_t got = half::from_float(half::bits_float(fbits));
        if (got != hbits && bad++ < 10)
            std::printf("  from_float(0x%08X) = 0x%04X, Python says 0x%04X\n", fbits, got, hbits);
        checked++;
    }
    std::fclose(f);

    // to_float must be the exact inverse for every non-NaN binary16 value.
    long rt_bad = 0;
    for (uint32_t h = 0; h <= 0xFFFFu; h++) {
        if ((h & 0x7C00u) == 0x7C00u && (h & 0x3FFu))
            continue;  // NaN
        if (half::from_float(half::to_float((uint16_t)h)) != h && rt_bad++ < 10)
            std::printf("  round trip of 0x%04X failed\n", h);
    }
    std::printf("binary16: %ld float32 values vs Python, %ld bad; 63488 round trips, %ld bad\n",
                checked, bad, rt_bad);
    return bad || rt_bad || checked == 0;
}

static int check_fft(const char *path) {
    FILE *f = std::fopen(path, "r");
    if (!f) {
        std::perror(path);
        return 1;
    }
    int n, stages, cases = 0, failed = 0;
    while (std::fscanf(f, "%d %d", &n, &stages) == 2) {
        std::vector<uint32_t> data(n), want(n);
        bool ok = true;
        for (auto &w : data) ok &= std::fscanf(f, "%x", &w) == 1;
        for (auto &w : want) ok &= std::fscanf(f, "%x", &w) == 1;
        if (!ok) {
            std::printf("  truncated vector file at case %d\n", cases);
            failed++;
            break;
        }
        cases++;
        if (!fft_ref::run(data.data(), n, stages)) {
            std::printf("  n=%d stages=%d: run() rejected the size\n", n, stages);
            failed++;
            continue;
        }
        int mismatches = 0, first = -1;
        for (int i = 0; i < n; i++) {
            if (data[i] != want[i]) {
                if (first < 0) first = i;
                mismatches++;
            }
        }
        if (mismatches) {
            failed++;
            std::printf("  n=%d stages=%d: %d/%d words differ, first [%d] got 0x%08X want 0x%08X\n",
                        n, stages, mismatches, n, first, data[first], want[first]);
        }
    }
    std::fclose(f);
    std::printf("fft: %d cases, %d failed\n", cases, failed);
    return failed || cases == 0;
}

int main(int argc, char **argv) {
    if (argc != 3) {
        std::fprintf(stderr, "usage: %s half_vectors.txt fft_vectors.txt\n", argv[0]);
        return 2;
    }
    const int rc = check_half(argv[1]) | check_fft(argv[2]);
    std::puts(rc ? "FAIL" : "PASS");
    return rc;
}
