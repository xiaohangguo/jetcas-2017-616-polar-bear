#!/usr/bin/env python3
"""Run BER/FER curves for PolarBear golden model (multiprocessing)."""
import json
import os
import sys
import time
import multiprocessing as mp
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'model'))
import polar_model as pm
import unrolled_model as um

OUT_DIR = os.path.join(HERE, '..', 'results')
N = 1024
NL = 10


def _flex_worker(task):
    kind, snr_idx, ebn0, n_frames, seed, delta = task
    n = NL
    crc = kind in ('scf_fixed', 'scf_float', 'scl_fixed', 'scl_float')
    k_info = 520 if crc else 512
    info = pm.info_set(n, k_info)
    fm = pm.frozen_mask_from_info(n, info)
    sched = pm.build_schedule(n)
    rate = 0.5
    rng = np.random.default_rng(seed)
    ferr = berr = 0
    att_sum = 0
    att_hist = {}
    t0 = time.time()
    for _ in range(n_frames):
        payload = rng.integers(0, 2, 512, dtype=np.uint8)
        cw, _ = pm.encode(payload, fm, crc=crc)
        if kind.endswith('_float'):
            llr = pm.bpsk_llr(cw, ebn0, rate, rng)
        else:
            llr = pm.bpsk_llr(cw, ebn0, rate, rng, quant_bits=6, delta=delta)
        if kind == 'sc_float':
            u, _, _ = pm.decode_sc_float(llr, fm, n, sched, crc_en=False)
        elif kind == 'sc_fixed':
            u, _, _ = pm.decode_sc_fixed(llr, fm, n, 6, sched, crc_en=False)
        elif kind == 'scf_fixed':
            r = pm.scf_decode_fixed(llr, fm, n, 6, T=8, schedule=sched)
            u = r['u']; att_sum += r['attempts']
            att_hist[str(r['attempts'])] = att_hist.get(str(r['attempts']), 0) + 1
        elif kind == 'scf_float':
            r = pm.scf_decode_float(llr, fm, n, T=8, schedule=sched)
            u = r['u']; att_sum += r['attempts']
            att_hist[str(r['attempts'])] = att_hist.get(str(r['attempts']), 0) + 1
        elif kind == 'scl_fixed':
            r = pm.scl_decode(llr, fm, n, L=4, qi=6, float_mode=False,
                              crc_en=True, schedule=sched)
            u = r['u']
        elif kind == 'scl_float':
            r = pm.scl_decode(llr, fm, n, L=4, qi=None, float_mode=True,
                              crc_en=True, schedule=sched)
            u = r['u']
        else:
            raise ValueError(kind)
        est = u[info[:512]]
        nerr = int(np.sum(est != payload))
        if nerr:
            ferr += 1
            berr += nerr
    res = dict(kind=kind, ebn0_db=float(ebn0), snr_idx=snr_idx,
               n_frames=n_frames, seed=seed, qc=6, qi=6, delta=delta,
               frame_errors=ferr, bit_errors=berr, fer=ferr / n_frames,
               ber=berr / (n_frames * 512), wall_s=round(time.time() - t0, 1))
    if kind.startswith('scf'):
        res['avg_attempts'] = att_sum / n_frames
        res['attempt_hist'] = att_hist
    return res


def _unr_worker(task):
    kind, snr_idx, ebn0, n_frames, seed, delta = task
    info = pm.info_set(NL, 869)
    fm = pm.frozen_mask_from_info(NL, info)
    tree = um.build_tree(fm)
    rate = 869.0 / N
    rng = np.random.default_rng(seed)
    ferr = berr = 0
    t0 = time.time()
    for _ in range(n_frames):
        payload = rng.integers(0, 2, 869, dtype=np.uint8)
        cw, _ = pm.systematic_encode(payload, fm)
        llr_real = pm.bpsk_llr(cw, ebn0, rate, rng)
        if kind == 'unr_float':
            cw_est = um.decode_fastssc_float(tree, llr_real)
            est = cw_est[info]
        else:
            llr_q = um.quantize_channel(llr_real, delta)
            cw_est, est = um.decode_unrolled(llr_q, tree)
        nerr = int(np.sum(est != payload))
        if nerr:
            ferr += 1
            berr += nerr
    return dict(kind=kind, ebn0_db=float(ebn0), snr_idx=snr_idx,
                n_frames=n_frames, seed=seed, qc=4, qi=5, delta=delta,
                frame_errors=ferr, bit_errors=berr, fer=ferr / n_frames,
                ber=berr / (n_frames * 869), wall_s=round(time.time() - t0, 1))


def run_group(name, worker, kinds, snrs, n_frames, seed, delta=1.0,
              out_path=None):
    tasks = []
    for kind in kinds:
        for si, snr in enumerate(snrs):
            s = seed + (hash(kind) & 0xFFFF) * 131 + si * 1009
            s = seed + kinds.index(kind) * 100000 + si * 1009
            tasks.append((kind, si, snr, n_frames, s, delta))
    results = []
    with mp.Pool(processes=min(6, len(tasks))) as pool:
        for res in pool.imap_unordered(worker, tasks):
            results.append(res)
            print(name, res['kind'], res['ebn0_db'], 'FER=%.4g BER=%.3g' %
                  (res['fer'], res['ber']), flush=True)
    results.sort(key=lambda r: (r['kind'], r['ebn0_db']))
    if out_path is None:
        out_path = os.path.join(OUT_DIR, f'curves_{name}.json')
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=1, ensure_ascii=False)
    print('wrote', out_path, flush=True)
    return results


def main():
    part = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if part in ('sc', 'all'):
        run_group('sc', _flex_worker, ['sc_float', 'sc_fixed'],
                  [0.5, 1.0, 1.5, 2.0, 2.5, 3.0], 300, 616)
    if part in ('scf', 'all'):
        run_group('scf', _flex_worker, ['scf_float', 'scf_fixed'],
                  [0.5, 1.0, 1.5, 2.0, 2.5, 3.0], 200, 616)
    if part in ('scl', 'all'):
        run_group('scl', _flex_worker, ['scl_float', 'scl_fixed'],
                  [0.5, 1.0, 1.5, 2.0, 2.5, 3.0], 200, 616)
    if part in ('unr', 'all'):
        run_group('unr', _unr_worker, ['unr_float', 'unr_fixed'],
                  [2.5, 3.0, 3.5, 4.0, 4.5, 5.0], 800, 616, delta=1.0)
    if part in ('unr_delta', 'all'):
        results = []
        for delta in [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0]:
            r = run_group('unr_delta_%s' % delta, _unr_worker, ['unr_fixed'],
                          [4.0], 500, 616, delta=delta,
                          out_path=os.path.join(OUT_DIR, 'tmp_delta.json'))
            results.extend(r)
        with open(os.path.join(OUT_DIR, 'curves_unr_delta.json'), 'w',
                  encoding='utf-8') as f:
            json.dump(results, f, indent=1)


if __name__ == '__main__':
    main()
