#!/usr/bin/env python3
"""Generate RTL golden test vectors for unrolled_decoder."""
import os
import sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'model'))
import polar_model as pm
import unrolled_model as um


def to_hex(bits, width=1024):
    bits = np.asarray(bits, dtype=np.int64).ravel()
    v = 0
    for i in range(len(bits)):
        if bits[i] & 1:
            v |= (1 << i)
    return f'{v:0{width//4}x}'


def make_frame(rng, info, fm, ebn0=None, delta=1.0, noiseless=False):
    payload = rng.integers(0, 2, 869, dtype=np.uint8)
    cw, _ = pm.systematic_encode(payload, fm)
    if noiseless:
        llr_real = np.where(cw == 0, 7.0 * delta, -7.0 * delta)
        llr_q = np.where(cw == 0, 7, -7).astype(np.int64)
    else:
        llr_real = pm.bpsk_llr(cw, ebn0, 869.0 / 1024.0, rng)
        llr_q = um.quantize_channel(llr_real, delta)
    cw_est, pay_est = um.decode_unrolled(llr_q)
    # expected output is the bit-true model's codeword/payload estimate
    return llr_q, cw_est, pay_est


def write_case(path, frames, gap):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(f'{len(frames)} {gap}\n')
        for llr_q, cw_est, pay_est in frames:
            f.write(to_hex(cw_est, 1024) + '\n')
            f.write(to_hex(pay_est, 1024) + '\n')
            for v in llr_q:
                f.write(f'{int(v)}\n')
    print('wrote', path, 'frames', len(frames), 'gap', gap)


def main(outdir, seed=616, delta=1.0):
    os.makedirs(outdir, exist_ok=True)
    info = pm.info_set(um.NL, 869)
    fm = pm.frozen_mask_from_info(um.NL, info)
    rng = np.random.default_rng(seed)

    # 1) single frame noiseless
    frames = [make_frame(rng, info, fm, noiseless=True)]
    write_case(os.path.join(outdir, 'unr_single_noiseless.txt'), frames, 50)
    # 2) single noisy at 4 dB (golden = fast-SSC model estimate)
    frames = [make_frame(rng, info, fm, ebn0=4.0, delta=delta)]
    write_case(os.path.join(outdir, 'unr_single_4db.txt'), frames, 50)
    # 3) overlap: 12 frames at 4.0-5.0 dB, inject every 50 cycles
    frames = []
    for k in range(12):
        ebn0 = 4.0 + 0.1 * k
        frames.append(make_frame(rng, info, fm, ebn0=ebn0, delta=delta))
    write_case(os.path.join(outdir, 'unr_overlap.txt'), frames, 50)
    # 4) extreme random +-7 (systematic info tests)
    llr_x = rng.choice(np.array([-7, 7]), size=1024).astype(np.int64)
    cw_est, pay_est = um.decode_unrolled(llr_x)
    write_case(os.path.join(outdir, 'unr_extreme.txt'),
               [(llr_x, cw_est, pay_est)], 50)
    # 5) all +7 (all-zero codeword is valid systematic codeword for zero payload)
    llr_p = np.full(1024, 7, dtype=np.int64)
    cw_est, pay_est = um.decode_unrolled(llr_p)
    write_case(os.path.join(outdir, 'unr_zero.txt'),
               [(llr_p, cw_est, pay_est)], 50)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'sim/vectors',
         int(sys.argv[2]) if len(sys.argv) > 2 else 616,
         float(sys.argv[3]) if len(sys.argv) > 3 else 1.0)
