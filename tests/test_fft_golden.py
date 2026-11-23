from pathlib import Path
import unittest
from fft_golden import bits, half, scalar, pack, expected_words, generate_vectors

class GoldenTests(unittest.TestCase):
    def test_round_each_operation(self):
        self.assertEqual(scalar(1.0, 2**-11, 'add'), 1.0)
        self.assertEqual(scalar(scalar(1.0, 2**-11, 'add'), 2**-11, 'add'), 1.0)
        self.assertNotEqual(bits(1 + 2**-10), bits(1.0))
    def test_signed_subnormal_flush(self):
        self.assertEqual(bits(scalar(half(0x8001), 1.0, 'mul')), 0x8000)
        self.assertEqual(bits(scalar(2**-14, 0.5, 'mul')), 0)
    def test_impulse_all_sizes(self):
        for n in (8,16,32,64,128,256,512,1024):
            actual=expected_words([0x3c000000]+[0]*(n-1), n.bit_length()-1)
            self.assertEqual(actual,[0x3c000000]*n)
    def test_partial_stage(self):
        self.assertEqual(expected_words([0x3c000000]+[0]*7,1), [0x3c000000,0,0,0,0x3c000000,0,0,0x8000])
    def test_seed_and_validation(self):
        self.assertEqual(generate_vectors(16,4,42),generate_vectors(16,4,42))
        with self.assertRaises(ValueError): generate_vectors(8,9,42)

if __name__=='__main__': unittest.main()
