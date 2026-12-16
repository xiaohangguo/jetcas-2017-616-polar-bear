#!/usr/bin/env python3
"""Generate extra randomized test vectors for flex_decoder."""
import os
import sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'model'))
import polar_model as pm
from gen_vectors import emit


def main(outdir):
    os.makedirs(outdir, exist_ok=True)
    n = 10
    N = 1024
    sched = pm.build_schedule(n)
    fm512 = pm.frozen_mask_from_info(n, pm.info_set(n, 512))
    fm520 = pm.frozen_mask_from_info(n, pm.info_set(n, 520))

    # several noisy frames per mode, deterministic per-case seeds
    cases = []
    for idx, snr in enumerate([1.0, 2.0, 2.8]):
        rng = np.random.default_rng(6160 + idx)
        p = rng.integers(0, 2, 512, dtype=np.uint8)
        cw, _ = pm.encode(p, fm512, crc=False)
        llr = pm.bpsk_llr(cw, snr, 0.5, rng, quant_bits=6)
        u, _, _ = pm.decode_sc_fixed(llr, fm512, n, 6, sched, crc_en=False)
        emit(os.path.join(outdir, f'rand_sc_{idx}.txt'), 0, fm512, llr, u, 1, 1,
             f'SC rand snr={snr}')
    for idx, snr in enumerate([1.5, 2.2]):
        rng = np.random.default_rng(6170 + idx)
        p = rng.integers(0, 2, 512, dtype=np.uint8)
        cw, _ = pm.encode(p, fm520, crc=True)
        llr = pm.bpsk_llr(cw, snr, 0.5, rng, quant_bits=6)
        r = pm.scf_decode_fixed(llr, fm520, n, 6, T=8, schedule=sched)
        emit(os.path.join(outdir, f'rand_scf_{idx}.txt'), 1, fm520, llr, r['u'],
             r['crc_ok'], r['attempts'],
             f"SCF rand snr={snr} att={r['attempts']} crc={r['crc_ok']}")
    for idx, snr in enumerate([1.5, 2.2]):
        rng = np.random.default_rng(6180 + idx)
        p = rng.integers(0, 2, 512, dtype=np.uint8)
        cw, _ = pm.encode(p, fm520, crc=True)
        llr = pm.bpsk_llr(cw, snr, 0.5, rng, quant_bits=6)
        r = pm.scl_decode(llr, fm520, n, L=4, qi=6, float_mode=False,
                          crc_en=True, schedule=sched)
        emit(os.path.join(outdir, f'rand_scl_{idx}.txt'), 2, fm520, llr, r['u'],
             r['crc_ok'], 1,
             f"SCL rand snr={snr} crc={r['crc_ok']} pm={r['pm']}")
    # random frozen mask (arbitrary configurable mask), SC high SNR
    rngm = np.random.default_rng(6190)
    info = np.sort(rngm.choice(N, size=512, replace=False))
    fm_rand = pm.frozen_mask_from_info(n, info)
    p = rngm.integers(0, 2, 512, dtype=np.uint8)
    cw, _ = pm.encode(p, fm_rand, crc=False)
    llr = pm.bpsk_llr(cw, 6.0, 0.5, rngm, quant_bits=6)
    u, _, _ = pm.decode_sc_fixed(llr, fm_rand, n, 6, sched, crc_en=False)
    emit(os.path.join(outdir, 'rand_sc_mask.txt'), 0, fm_rand, llr, u, 1, 1,
         'SC random frozen mask')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'sim/vectors')
