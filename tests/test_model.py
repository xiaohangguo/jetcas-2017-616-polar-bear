"""Unit tests for model/polar_model.py and model/unrolled_model.py.

Run: python3 -m unittest discover -s tests -v
"""
import os
import sys
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "model") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "model"))

import polar_model as pm
import unrolled_model as um


class TestPolarModel(unittest.TestCase):
    def test_frozen_sets(self):
        for k in (512, 520, 869):
            ii = pm.info_set(10, k)
            fm = pm.frozen_mask_from_info(10, ii)
            self.assertEqual(int(np.sum(~fm)), k)
            self.assertEqual(len(set(ii.tolist())), k)
        # PW(1024,512) first information bit b=127 -> SC latency formula 1833
        fm512 = pm.frozen_mask_from_info(10, pm.info_set(10, 512))
        self.assertEqual(pm.first_info_index(fm512), 127)
        self.assertEqual(pm.sc_latency_formula(1024, 127), 1833)

    def test_systematic_encode(self):
        rng = np.random.default_rng(616)
        for k, n in ((512, 10), (520, 10), (869, 10)):
            ii = pm.info_set(n, k)
            fm = pm.frozen_mask_from_info(n, ii)
            payload = rng.integers(0, 2, k, dtype=np.uint8)
            cw, u = pm.systematic_encode(payload, fm)
            np.testing.assert_array_equal(cw[ii], payload)
            np.testing.assert_array_equal(pm.polar_transform(u), cw)
            self.assertEqual(int(np.sum(u[fm])), 0)

    def test_crc8(self):
        rng = np.random.default_rng(616)
        payload = rng.integers(0, 2, 512, dtype=np.uint8)
        bits = pm.crc8_bits(payload)
        self.assertEqual(len(bits), 8)
        self.assertEqual(pm.crc8_register(list(payload) + bits), 0)
        self.assertNotEqual(pm.crc8_register(list(payload) + [b ^ 1 for b in bits]), 0)

    def test_sc_fixed_noiseless(self):
        # all-zero code is decoded as all-zero u with noiseless positive LLRs
        n = 8
        fm = pm.frozen_mask_from_info(n, pm.info_set(n, 64))
        llr = np.full(1 << n, 16, dtype=np.int64)
        u, _, reg = pm.decode_sc_fixed(llr, fm, n, 6, pm.build_schedule(n), crc_en=False)
        np.testing.assert_array_equal(u, np.zeros(1 << n, dtype=np.uint8))
        self.assertEqual(int(reg), 0)


class TestUnrolledModel(unittest.TestCase):
    def test_noiseless_systematic(self):
        rng = np.random.default_rng(616)
        info = pm.info_set(um.NL, 869)
        fm = pm.frozen_mask_from_info(um.NL, info)
        payload = rng.integers(0, 2, 869, dtype=np.uint8)
        cw, _ = pm.systematic_encode(payload, fm)
        llr = np.where(cw == 0, 7, -7).astype(np.int64)
        cw_est, pay_est = um.decode_unrolled(llr)
        np.testing.assert_array_equal(cw_est, cw)
        np.testing.assert_array_equal(pay_est, payload)


if __name__ == "__main__":
    unittest.main()
