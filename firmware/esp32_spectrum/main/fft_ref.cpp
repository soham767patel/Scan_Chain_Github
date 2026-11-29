#include "fft_ref.h"

#include "half.h"
#include "twiddle_rom.h"

namespace fft_ref {

namespace {

// fft_golden.scalar(): flush both operands, op, round to binary16, flush.
inline float add(float a, float b) { return half::q(half::q(a) + half::q(b)); }
inline float sub(float a, float b) { return half::q(half::q(a) - half::q(b)); }
inline float mul(float a, float b) { return half::q(half::q(a) * half::q(b)); }

}  // namespace

bool valid_points(int n) {
    return n >= kMinPoints && n <= kMaxPoints && (n & (n - 1)) == 0;
}

int log2_points(int n) {
    int bits = 0;
    while ((1 << bits) < n)
        bits++;
    return bits;
}

bool run(uint32_t *data, int n, int stages) {
    if (!valid_points(n) || stages < 1 || stages > log2_points(n))
        return false;

    int stride = n / 2;
    for (int s = 0; s < stages; s++) {
        for (int base = 0; base < n; base += 2 * stride) {
            for (int offset = 0; offset < stride; offset++) {
                const int i = base + offset;
                const int j = i + stride;
                const uint32_t w = kTwiddleRom[offset * kTwiddleRomSize / stride];
                const float wr = half::re(w), wi = half::im(w);
                const float ar = half::re(data[i]), ai = half::im(data[i]);
                const float br = half::re(data[j]), bi = half::im(data[j]);

                // fft_golden.butterfly(), operation for operation.
                const float tr = add(ar, br), ti = add(ai, bi);
                const float dr = sub(ar, br), di = sub(ai, bi);
                const float ac = mul(dr, wr), bd = mul(di, wi);
                const float ad = mul(dr, wi), bc = mul(di, wr);

                data[i] = half::pack(tr, ti);
                data[j] = half::pack(sub(ac, bd), add(ad, bc));
            }
        }
        stride /= 2;
    }
    return true;
}

}  // namespace fft_ref
