#!/usr/bin/env python3
"""Golden model for the dedicated unrolled (fast-SSC) (1024,869) systematic
polar decoder (PolarBear reproduction).

Parameters: N=1024, K=869 payload, systematic encoding, Qi=5 internal LLR,
Qc=4 channel LLR, CRC not used, fast-SSC constituent rules:
  Rate-0 node (all frozen): beta = 0
  Rate-1 node (all info):  beta_j = (alpha_j < 0)
  Rep node (single info bit, length <= 8): beta = all equal to (sum alpha < 0)
  SPC node (single frozen bit, length <= 4): beta = hard(alpha); if odd parity,
      flip beta at argmin |alpha| (lowest index on ties)
  Internal node: F/G/Combine with 5-bit symmetric saturation [-15,15].
Root beta is the estimated codeword; payload = beta[info_idx] (systematic).
"""
import numpy as np
import polar_model as pm

N = 1024
NL = 10
QC = 4
QI = 5
LIM = (1 << (QI - 1)) - 1  # 15
QC_LIM = (1 << (QC - 1)) - 1  # 7


def build_tree(frozen_mask=None):
    if frozen_mask is None:
        info = pm.info_set(NL, 869)
        frozen_mask = pm.frozen_mask_from_info(NL, info)
    fm = np.asarray(frozen_mask, dtype=bool)

    def classify(off, l):
        M = 1 << l
        info_c = int((~fm[off:off + M]).sum())
        frozen = M - info_c
        if info_c == 0:
            return ('rate0', l, off, M)
        if frozen == 0:
            return ('rate1', l, off, M)
        if info_c == 1 and M <= 8:
            pos = int(np.argmax(~fm[off:off + M]))
            return ('rep', l, off, M, pos)
        if frozen == 1 and M <= 4:
            pos = int(np.argmax(fm[off:off + M]))
            return ('spc', l, off, M, pos)
        return None

    def build(off, l):
        c = classify(off, l)
        if c is not None:
            return {'kind': c[0], 'l': l, 'off': off, 'M': 1 << l,
                    'pos': c[4] if len(c) > 4 else None}
        h = 1 << (l - 1)
        return {'kind': 'node', 'l': l, 'off': off, 'M': 1 << l,
                'left': build(off, l - 1), 'right': build(off + h, l - 1)}

    return build(0, NL)


def f_fix(a, b):
    s = np.sign(a) * np.sign(b)
    m = np.minimum(np.abs(a), np.abs(b))
    return np.clip(s * m, -LIM, LIM).astype(np.int64)


def g_fix(a, b, u):
    return np.clip(b + (1 - 2 * u.astype(np.int64)) * a, -LIM, LIM).astype(np.int64)


def decode_fastssc(node, alpha):
    """alpha: length M signed int array (internal Qi values); returns beta bits."""
    k = node['kind']
    if k == 'rate0':
        return np.zeros(node['M'], dtype=np.uint8)
    if k == 'rate1':
        return (alpha < 0).astype(np.uint8)
    if k == 'rep':
        bit = 1 if int(np.sum(alpha.astype(np.int64))) < 0 else 0
        return np.full(node['M'], bit, dtype=np.uint8)
    if k == 'spc':
        beta = (alpha < 0).astype(np.uint8)
        if int(beta.sum()) & 1:
            mags = np.abs(alpha.astype(np.int64))
            j = int(np.argmin(mags))  # lowest index on ties
            beta[j] ^= 1
        return beta
    l = node['l']
    M = 1 << l
    H = M >> 1
    a = alpha[:H]
    b = alpha[H:]
    bl = decode_fastssc(node['left'], f_fix(a, b))
    br = decode_fastssc(node['right'], g_fix(a, b, bl))
    return np.concatenate([bl ^ br, br])


def quantize_channel(llr_real, delta=1.0):
    q = np.rint(np.asarray(llr_real, dtype=np.float64) / delta)
    return np.clip(q, -QC_LIM, QC_LIM).astype(np.int64)


def decode_unrolled(llr_q, tree=None):
    """llr_q: length 1024 signed int channel LLR (4-bit range). Returns
    (codeword_est, payload_est)."""
    if tree is None:
        tree = build_tree()
    alpha = np.asarray(llr_q, dtype=np.int64)
    cw = decode_fastssc(tree, alpha)
    info = pm.info_set(NL, 869)
    return cw, cw[info]


def simulate(params=None):
    """Run BER/FER simulation for unrolled decoder (fixed-point and float)."""
    if params is None:
        params = {}
    ebn0_list = params.get('ebn0_list', [3.0, 3.5, 4.0, 4.5, 5.0, 5.5])
    n_frames = params.get('n_frames', 200)
    seed = params.get('seed', 616)
    delta = params.get('delta', 1.0)
    float_mode = params.get('float', False)
    tree = build_tree()
    info = pm.info_set(NL, 869)
    fm = pm.frozen_mask_from_info(NL, info)
    rng = np.random.default_rng(seed)
    rate = 869.0 / N
    out = []
    for ebn0 in ebn0_list:
        ferr = 0
        berr = 0
        for _ in range(n_frames):
            payload = rng.integers(0, 2, 869, dtype=np.uint8)
            cw, _ = pm.systematic_encode(payload, fm)
            llr_real = pm.bpsk_llr(cw, ebn0, rate, rng)
            if float_mode:
                cw_est = decode_fastssc_float(tree, llr_real)
                pay_est = cw_est[info]
            else:
                llr_q = quantize_channel(llr_real, delta)
                cw_est, pay_est = decode_unrolled(llr_q, tree)
            nerr = int(np.sum(pay_est != payload))
            if nerr:
                ferr += 1
                berr += nerr
        out.append(dict(ebn0_db=ebn0, n_frames=n_frames, seed=seed,
                        fer=ferr / n_frames, ber=berr / (n_frames * 869),
                        frame_errors=ferr, bit_errors=berr))
    return out


def decode_fastssc_float(node, alpha):
    """Floating-point fast-SSC reference (exact boxplus f, linear g)."""
    k = node['kind']
    if k == 'rate0':
        return np.zeros(node['M'], dtype=np.uint8)
    if k == 'rate1':
        return (alpha < 0).astype(np.uint8)
    if k == 'rep':
        bit = 1 if float(np.sum(alpha)) < 0 else 0
        return np.full(node['M'], bit, dtype=np.uint8)
    if k == 'spc':
        beta = (alpha < 0).astype(np.uint8)
        if int(beta.sum()) & 1:
            j = int(np.argmin(np.abs(alpha)))
            beta[j] ^= 1
        return beta
    H = node['M'] >> 1
    a = alpha[:H]
    b = alpha[H:]
    bl = decode_fastssc_float(node['left'], pm.f_float(a, b))
    br = decode_fastssc_float(node['right'], b + (1 - 2.0 * bl) * a)
    return np.concatenate([bl ^ br, br])


if __name__ == '__main__':
    tree = build_tree()
    rng = np.random.default_rng(616)
    info = pm.info_set(NL, 869)
    fm = pm.frozen_mask_from_info(NL, info)
    payload = rng.integers(0, 2, 869, dtype=np.uint8)
    cw, u = pm.systematic_encode(payload, fm)
    lim = 7
    llr = np.where(cw == 0, lim, -lim).astype(np.int64)
    cw_est, pay_est = decode_unrolled(llr, tree)
    print('noiseless decode ok:', np.array_equal(pay_est, payload))
    from collections import Counter
    c = Counter()
    def walk(t):
        c[t['kind']] += 1
        if t['kind'] == 'node':
            walk(t['left']); walk(t['right'])
    walk(tree)
    print('node kinds:', dict(c))
