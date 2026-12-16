#!/usr/bin/env python3
"""Generate additional directed test vectors (retry/paths/edge cases) for flex_decoder."""
import os
import sys
import time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'model'))
import polar_model as pm
from gen_vectors import emit, bits_to_hex


def main(outdir, seed=616):
    os.makedirs(outdir, exist_ok=True)
    n = 10
    N = 1024
    sched = pm.build_schedule(n)
    rng = np.random.default_rng(seed)
    fm512 = pm.frozen_mask_from_info(n, pm.info_set(n, 512))
    fm520 = pm.frozen_mask_from_info(n, pm.info_set(n, 520))

    # --- SCF directed: find retry-success and exhausted frames at 1.5 dB ---
    attempts_hist = {}
    found_retry = False
    found_exhaust = False
    fcount = 0
    t0 = time.time()
    while (not found_retry or not found_exhaust) and fcount < 400:
        payload = rng.integers(0, 2, 512, dtype=np.uint8)
        cw, _ = pm.encode(payload, fm520, crc=True)
        llr = pm.bpsk_llr(cw, 1.5, 0.5, rng, quant_bits=6)
        r = pm.scf_decode_fixed(llr, fm520, n, 6, T=8, schedule=sched)
        attempts_hist[r['attempts']] = attempts_hist.get(r['attempts'], 0) + 1
        if not found_retry and r['crc_ok'] and 2 <= r['attempts'] <= 8:
            emit(os.path.join(outdir, 'case_scf_retry.txt'), 1, fm520, llr,
                 r['u'], 1, r['attempts'],
                 f"SCF retry frame {fcount} att={r['attempts']}")
            found_retry = True
        if not found_exhaust and (not r['crc_ok']) and r['attempts'] == 8:
            emit(os.path.join(outdir, 'case_scf_exhaust.txt'), 1, fm520, llr,
                 r['u'], 0, r['attempts'],
                 f"SCF exhausted frame {fcount}")
            found_exhaust = True
        fcount += 1
    print('SCF search frames', fcount, 'attempts_hist', attempts_hist,
          'time', round(time.time() - t0, 1))
    if not found_retry:
        print('WARNING: no retry vector found')
    if not found_exhaust:
        print('WARNING: no exhausted vector found')

    # --- SCL fallback: no candidate passes CRC (low SNR 0.0 dB) ---
    found_fb = False
    fcount2 = 0
    t0 = time.time()
    rng2 = np.random.default_rng(seed + 1)
    while not found_fb and fcount2 < 200:
        payload = rng2.integers(0, 2, 512, dtype=np.uint8)
        cw, _ = pm.encode(payload, fm520, crc=True)
        llr = pm.bpsk_llr(cw, 0.0, 0.5, rng2, quant_bits=6)
        r = pm.scl_decode(llr, fm520, n, L=4, qi=6, float_mode=False,
                          crc_en=True, schedule=sched)
        if not r['crc_ok']:
            emit(os.path.join(outdir, 'case_scl_fallback.txt'), 2, fm520, llr,
                 r['u'], 0, 1,
                 f"SCL fallback frame {fcount2} pm={r['pm']} pms={r['path_pms']}")
            found_fb = True
        fcount2 += 1
    print('SCL fallback search frames', fcount2, 'time',
          round(time.time() - t0, 1))

    # --- tie / extreme LLR vectors ---
    # SCL all-zero LLR ties
    llr0 = np.zeros(N, dtype=np.int64)
    r = pm.scl_decode(llr0, fm520, n, L=4, qi=6, float_mode=False,
                      crc_en=True, schedule=sched)
    emit(os.path.join(outdir, 'case_scl_tie_zero.txt'), 2, fm520, llr0, r['u'],
         r['crc_ok'], 1, f"SCL tie-zero crc={r['crc_ok']} pms={r['path_pms']}")

    # SCF all-zero LLR (ties in sorter, exhausted)
    r = pm.scf_decode_fixed(llr0, fm520, n, 6, T=8, schedule=sched)
    emit(os.path.join(outdir, 'case_scf_tie_zero.txt'), 1, fm520, llr0, r['u'],
         r['crc_ok'], r['attempts'], 'SCF tie-zero')

    # SCF all +31 (high reliability, all-zero frame CRC? all-zero payload valid CRC?)
    llr_ext = np.full(N, 31, dtype=np.int64)
    r = pm.scf_decode_fixed(llr_ext, fm520, n, 6, T=8, schedule=sched)
    emit(os.path.join(outdir, 'case_scf_max.txt'), 1, fm520, llr_ext, r['u'],
         r['crc_ok'], r['attempts'], 'SCF all +31')

    # SC extreme alternating +31/-31
    llr_alt = np.array([31 if (i % 2 == 0) else -31 for i in range(N)],
                       dtype=np.int64)
    u_exp, _, _ = pm.decode_sc_fixed(llr_alt, fm512, n, 6, sched, crc_en=False)
    emit(os.path.join(outdir, 'case_sc_extreme.txt'), 0, fm512, llr_alt, u_exp,
         1, 1, 'SC alternating extreme')

    # SCL extreme random +-31
    rng3 = np.random.default_rng(seed + 2)
    llr_er = rng3.choice(np.array([-31, 31]), size=N).astype(np.int64)
    r = pm.scl_decode(llr_er, fm520, n, L=4, qi=6, float_mode=False,
                      crc_en=True, schedule=sched)
    emit(os.path.join(outdir, 'case_scl_extreme.txt'), 2, fm520, llr_er, r['u'],
         r['crc_ok'], 1, f"SCL extreme crc={r['crc_ok']}")

    # SC noiseless non-zero high-SNR codeword
    rng4 = np.random.default_rng(seed + 3)
    payload = rng4.integers(0, 2, 512, dtype=np.uint8)
    cw, u_true = pm.encode(payload, fm512, crc=False)
    llr = np.where(cw == 0, 31, -31).astype(np.int64)
    emit(os.path.join(outdir, 'case_sc_noiseless.txt'), 0, fm512, llr, u_true,
         1, 1, 'SC noiseless random codeword')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'sim/vectors',
         int(sys.argv[2]) if len(sys.argv) > 2 else 616)
