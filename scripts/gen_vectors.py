#!/usr/bin/env python3
"""Generate RTL golden test vectors for flex_decoder (SC/SCF/SCL)."""
import os
import sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'model'))
import polar_model as pm


def bits_to_hex(bits):
    bits = np.asarray(bits, dtype=np.int64).ravel()
    v = 0
    for i in range(len(bits)):
        if bits[i] & 1:
            v |= (1 << i)
    return f'{v:0256x}'


def write_case(path, mode, frozen_mask, llr_q, u_exp, crc_ok, attempts,
               comment=''):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(f'# {comment}\n')
        # TB fscanf does not skip comments; we keep header clean below

def emit(path, mode, frozen_mask, llr_q, u_exp, crc_ok, attempts, comment=''):
    llr_q = np.asarray(llr_q, dtype=np.int64)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(f'{mode} {int(crc_ok)} {int(attempts)}\n')
        f.write(bits_to_hex(frozen_mask) + '\n')
        f.write(bits_to_hex(u_exp) + '\n')
        for v in llr_q:
            f.write(f'{int(v)}\n')
    print(f'wrote {path} ({comment})')


def main(outdir, seed=616):
    os.makedirs(outdir, exist_ok=True)
    n = 10
    N = 1024
    sched = pm.build_schedule(n)
    rng = np.random.default_rng(seed)

    # Code definitions
    info512 = pm.info_set(n, 512)
    fm512 = pm.frozen_mask_from_info(n, info512)
    info520 = pm.info_set(n, 520)
    fm520 = pm.frozen_mask_from_info(n, info520)

    # 1) SC: all-zero codeword, high SNR
    llr = np.zeros(N, dtype=np.int64)
    u_exp, _, _ = pm.decode_sc_fixed(llr, fm512, n, 6, sched, crc_en=False)
    emit(os.path.join(outdir, 'case_sc_zero.txt'), 0, fm512, llr, u_exp, 1, 1,
         'SC all-zero noiseless')

    # 2) SC: random payload at Eb/N0=6 dB, Q6
    payload = rng.integers(0, 2, 512, dtype=np.uint8)
    cw, u_true = pm.encode(payload, fm512, crc=False)
    llr = pm.bpsk_llr(cw, 6.0, 0.5, rng, quant_bits=6)
    u_exp, _, _ = pm.decode_sc_fixed(llr, fm512, n, 6, sched, crc_en=False)
    emit(os.path.join(outdir, 'case_sc_rand.txt'), 0, fm512, llr, u_exp, 1, 1,
         'SC random payload 6dB')

    # 3) SCF: high SNR CRC mode, random payload
    payload = rng.integers(0, 2, 512, dtype=np.uint8)
    cw, u_true = pm.encode(payload, fm520, crc=True)
    llr = pm.bpsk_llr(cw, 6.0, 0.5, rng, quant_bits=6)
    r = pm.scf_decode_fixed(llr, fm520, n, 6, T=8, schedule=sched)
    emit(os.path.join(outdir, 'case_scf_hi.txt'), 1, fm520, llr, r['u'],
         r['crc_ok'], r['attempts'], f"SCF hi att={r['attempts']}")

    # 4) SCL: high SNR CRC mode, random payload
    payload = rng.integers(0, 2, 512, dtype=np.uint8)
    cw, u_true = pm.encode(payload, fm520, crc=True)
    llr = pm.bpsk_llr(cw, 6.0, 0.5, rng, quant_bits=6)
    r = pm.scl_decode(llr, fm520, n, L=4, qi=6, float_mode=False,
                      crc_en=True, schedule=sched)
    emit(os.path.join(outdir, 'case_scl_hi.txt'), 2, fm520, llr, r['u'],
         r['crc_ok'], 1, f"SCL hi crc={r['crc_ok']} pm={r['pm']}")

    # 5) SCL: all-zero codeword high SNR
    llr = np.full(N, 12, dtype=np.int64)
    r = pm.scl_decode(llr, fm520, n, L=4, qi=6, float_mode=False,
                      crc_en=True, schedule=sched)
    emit(os.path.join(outdir, 'case_scl_zero.txt'), 2, fm520, llr, r['u'],
         r['crc_ok'], 1, 'SCL all-zero')


if __name__ == '__main__':
    outdir = sys.argv[1] if len(sys.argv) > 1 else 'sim/vectors'
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 616
    main(outdir, seed)
