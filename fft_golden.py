"""Operation-rounded binary16 DIF FFT for the AMD FPGA port.

Real occupies bits 31:16, imaginary bits 15:0. Results stay in raw SRAM
order (bit-reversed frequency order for a complete FFT). No output tolerance.

FLUSH_SUBNORMALS = True matches the AMD floating-point IP (denormals become
signed zero). The taped-out chip keeps subnormals (gradual underflow):
measured 2026-12-03, a 512 pt tone input differs in 46 words from the
flushing model and in none with FLUSH_SUBNORMALS = False, at 23.5 and
276 MHz alike. Random +-1 vectors almost never produce subnormals, so either
setting passes them.
"""
import math
import random
import struct
from pathlib import Path

FLUSH_SUBNORMALS = True   # False = the chip's behaviour (see the docstring)


def bits(value):
    try:
        return int.from_bytes(struct.pack(">e", value), "big")
    except OverflowError:
        return 0xfc00 if value < 0 else 0x7c00


def half(raw):
    return struct.unpack(">e", raw.to_bytes(2, "big"))[0]


def quantize(value):
    raw = bits(value)
    # AMD floating-point IP treats denormal operands/results as signed zero.
    if FLUSH_SUBNORMALS and raw & 0x7c00 == 0:
        raw &= 0x8000
    return half(raw)


def scalar(a, b, operation):
    a, b = quantize(a), quantize(b)
    if operation == "add":
        result = a + b
    elif operation == "sub":
        result = a - b
    elif operation == "mul":
        result = a * b
    else:
        raise ValueError(operation)
    return quantize(result)


def unpack(word):
    return half(word >> 16), half(word & 0xffff)


def pack(pair):
    return (bits(pair[0]) << 16) | bits(pair[1])


def validate(points, stages):
    if points not in (8,16,32,64,128,256,512,1024):
        raise ValueError("points must be a power of two from 8 through 1024")
    if not 1 <= stages <= points.bit_length()-1:
        raise ValueError("stages must be between 1 and log2(points)")


def butterfly(a, b, w):
    top = (scalar(a[0],b[0],"add"), scalar(a[1],b[1],"add"))
    dr, di = scalar(a[0],b[0],"sub"), scalar(a[1],b[1],"sub")
    ac, bd = scalar(dr,w[0],"mul"), scalar(di,w[1],"mul")
    ad, bc = scalar(dr,w[1],"mul"), scalar(di,w[0],"mul")
    return top, (scalar(ac,bd,"sub"), scalar(ad,bc,"add"))


def rom_words():
    words=[]
    for line in Path(__file__).with_name("fft_twiddle.hex").read_text().splitlines():
        address, word = line.split()
        if int(address[1:],16) != len(words):
            raise ValueError("Nonsequential twiddle ROM")
        words.append(unpack(int(word,16)))
    if len(words) != 512:
        raise ValueError("Expected 512 twiddle words")
    return words


def expected_words(inputs, stages):
    n=len(inputs)
    validate(n,stages)
    data=[unpack(word) for word in inputs]
    rom=rom_words()
    stride=n//2
    for _ in range(stages):
        for base in range(0,n,2*stride):
            for offset in range(stride):
                i=base+offset
                data[i],data[i+stride]=butterfly(data[i],data[i+stride],rom[offset*512//stride])
        stride//=2
    return [pack(value) for value in data]


def generate_vectors(points, stages, seed):
    validate(points,stages)
    rng=random.Random(seed)
    inputs=[pack((rng.uniform(-1,1),rng.uniform(-1,1))) for _ in range(points)]
    return inputs, expected_words(inputs,stages)
