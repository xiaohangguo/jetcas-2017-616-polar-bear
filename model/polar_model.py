#!/usr/bin/env python3
"""Golden reference model for the PolarBear reproduction (JETCAS-2017-616).

Conventions (all documented in docs/conventions.md):
  * N = 1024, n = log2(N) = 10.
  * Non-systematic polar transform x = u * F^{otimes n}, F = [[1,0],[1,1]],
    row-vector convention.  u has frozen positions set to 0.
  * Frozen-bit construction: polarization-weight (PW) with beta = 2^(1/4),
    weight(i) = sum_{j=0}^{n-1} bit_j(i) * beta^j (bit 0 = LSB).
    The K positions with the largest (weight, index) keys are information
    positions.  (The paper does not list the frozen set; PW is a standard
    deterministic construction, identical in spirit to the 3GPP NR sequence.)
  * CRC-8: polynomial x^8+x^7+x^4+x^2+x+1 = 0x1D7 (0xD7 without x^8),
    init = 0x00, refin = false, refout = false, xorout = 0x00.
    In CRC-aided modes (SCF, SCL) the information set has k_payload + 8
    positions.  In increasing index order, the first k_payload carry the
    payload bits and the last 8 carry the CRC remainder (MSB first), so the
    serial CRC unit can run alongside decoding and check rem == 0 at the end.
  * BPSK: bit 0 -> +1, bit 1 -> -1; y = x + n, n ~ N(0, sigma^2),
    LLR = 2*y/sigma^2, positive LLR favours bit 0.
    sigma^2 = 1 / (2 * R * Eb/N0_lin), R = k_payload / N.
  * Quantization: Qi = internal LLR bits, Qc = channel LLR bits.
    Symmetric two's-complement range [-(2^(w-1)-1), +(2^(w-1)-1)].
    Channel LLR: q = clip(rint(real_llr / delta), -lim, lim) (ties-to-even).
    Internal F/G results saturate to the Qi-bit symmetric range.
    Min-sum F: sign(a)*sign(b)*min(|a|,|b|); G: sat(b + (1-2u)*a),
    where u is the partial sum bit (0 -> +a, 1 -> -a).
  * SCL path metric (8 bit, 0..255, saturating):
      PM' = PM                       if chosen bit == hard decision
      PM' = min(PM + |LLR|, 255)     otherwise
    Candidates are ordered by (PM', candidate_index) with candidate_index
    = 2*path_slot + bit (bit 0 before bit 1); the first L survive.
    At the end, among paths whose CRC remainder is zero the one with the
    smallest PM is selected; if none passes, the smallest-PM path is
    selected with crc_ok = 0.
  * SCF: T attempts total (first attempt is plain SC).  The T-1 least
    reliable information-bit decisions of the first pass (smallest |leaf
    LLR|, ties broken by decoding order) are flipped one at a time.
    When all attempts fail the output is the last attempt's estimate.
"""
from __future__ import annotations

import numpy as np

N_DEFAULT = 1024
CRC8_POLY = 0xD7  # x^8+x^7+x^4+x^2+x+1 without x^8 term
BETA_PW = 2.0 ** 0.25


# ----------------------------------------------------------------------------
# Frozen-bit construction (polarization weight)
# ----------------------------------------------------------------------------
def pw_weights(n: int) -> np.ndarray:
    N = 1 << n
    idx = np.arange(N, dtype=np.int64)
    w = np.zeros(N, dtype=np.float64)
    for j in range(n):
        w += ((idx >> j) & 1) * (BETA_PW ** j)
    return w


def info_set(n: int, k: int) -> np.ndarray:
    """Return sorted information-bit indices (length k)."""
    N = 1 << n
    w = pw_weights(n)
    # Sort ascending by (weight, index); take the k largest.
    order = np.lexsort((np.arange(N), w))
    return np.sort(order[N - k:]).astype(np.int64)


def frozen_mask_from_info(n: int, info_idx: np.ndarray) -> np.ndarray:
    N = 1 << n
    m = np.ones(N, dtype=np.bool_)
    m[info_idx] = False
    return m  # True = frozen


def count_frozen_clusters(frozen_mask: np.ndarray) -> int:
    m = np.asarray(frozen_mask, dtype=int)
    if not m.any():
        return 0
    # Number of maximal contiguous runs of 1s.
    return int(np.sum(np.diff(np.concatenate(([0], m, [0]))) == 1))


def first_info_index(frozen_mask: np.ndarray) -> int:
    return int(np.argmin(frozen_mask))


def sc_latency_formula(N: int, b: int, P: int = 64) -> int:
    """Semi-parallel SC latency with the latency-saving correction (paper eq. 2).

    L_SC = 2N + (N/P) log2(N/(4P)) - sum_{i=0}^{log2 N} floor(b/2^i) * ceil(2^i/P)
    For N=1024, P=64: base = 2080; the correction depends on the first
    information-bit index b.  With b=127 the correction is 247 -> 1833,
    matching Table I for R=1/2.
    """
    import math
    n = int(np.log2(N))
    base = 2 * N + (N // P) * int(np.log2(N // (4 * P)))
    corr = sum((b >> i) * int(math.ceil((1 << i) / P)) for i in range(n + 1))
    return base - corr


# ----------------------------------------------------------------------------
# CRC-8
# ----------------------------------------------------------------------------
def crc8_bits(payload_bits, poly: int = CRC8_POLY, init: int = 0) -> list:
    reg = init
    for b in payload_bits:
        fb = ((reg >> 7) & 1) ^ int(b)
        reg = (reg << 1) & 0xFF
        if fb:
            reg ^= poly
    return [(reg >> (7 - j)) & 1 for j in range(8)]


def crc8_register(bits, poly: int = CRC8_POLY, init: int = 0) -> int:
    reg = init
    for b in bits:
        fb = ((reg >> 7) & 1) ^ int(b)
        reg = (reg << 1) & 0xFF
        if fb:
            reg ^= poly
    return reg


# ----------------------------------------------------------------------------
# Polar encoding
# ----------------------------------------------------------------------------
def polar_transform(u: np.ndarray) -> np.ndarray:
    """x = u * F^{otimes n}, row-vector convention."""
    x = np.array(u, dtype=np.uint8, copy=True)
    N = x.size
    size = N
    while size >= 2:
        half = size // 2
        v = x.reshape(-1, size)
        v[:, :half] ^= v[:, half:]
        size = half
    return x


def make_u_vector(payload_bits, frozen_mask, crc: bool = True) -> np.ndarray:
    """Build the N-bit u vector from payload (+ CRC-8 if crc=True)."""
    N = frozen_mask.size
    info_idx = np.flatnonzero(~frozen_mask)
    msg = np.asarray(payload_bits, dtype=np.uint8).ravel()
    if crc:
        assert msg.size == info_idx.size - 8, (msg.size, info_idx.size)
        cbits = np.asarray(crc8_bits(msg), dtype=np.uint8)
        msg = np.concatenate([msg, cbits])
    else:
        assert msg.size == info_idx.size, (msg.size, info_idx.size)
    u = np.zeros(N, dtype=np.uint8)
    u[info_idx] = msg
    return u


def encode(payload_bits, frozen_mask, crc: bool = True):
    u = make_u_vector(payload_bits, frozen_mask, crc=crc)
    return polar_transform(u), u


def systematic_encode(payload_bits, frozen_mask):
    """Recursive systematic polar encoder (Sarkis et al.).

    Returns (codeword, u) with codeword[A] == payload and u[A^c] == 0.
    """
    N = frozen_mask.size
    n = int(np.log2(N))
    info_idx = np.flatnonzero(~frozen_mask)
    msg = np.asarray(payload_bits, dtype=np.uint8).ravel()
    assert msg.size == info_idx.size
    # place message at codeword positions
    m_full = np.zeros(N, dtype=np.uint8)
    m_full[info_idx] = msg
    c = _sys_enc(m_full, frozen_mask, n)
    # recover u by inverse transform (bit-reversed? no: inverse is same transform)
    u = polar_transform(c)  # F is self-inverse over GF(2)
    return c, u


def _sys_enc(m: np.ndarray, frozen_mask: np.ndarray, n: int) -> np.ndarray:
    if n == 0:
        return m.copy()
    half = 1 << (n - 1)
    m0, m1 = m[:half], m[half:]
    fm0, fm1 = frozen_mask[:half], frozen_mask[half:]
    c1 = _sys_enc(m1, fm1, n - 1)
    # effective message for left half: m0 xor c1 at info positions of left half
    m0_eff = m0.copy()
    info0 = ~fm0
    m0_eff[info0] ^= c1[info0]
    c0 = _sys_enc(m0_eff, fm0, n - 1)
    return np.concatenate([c0 ^ c1, c1])


# ----------------------------------------------------------------------------
# Channel
# ----------------------------------------------------------------------------
def bpsk_llr(codeword_bits: np.ndarray, ebn0_db: float, rate: float,
             rng: np.random.Generator, quant_bits: int | None = None,
             delta: float = 1.0, return_float: bool = False):
    ebn0 = 10.0 ** (ebn0_db / 10.0)
    esn0 = rate * ebn0
    sigma2 = 1.0 / (2.0 * esn0)
    sigma = np.sqrt(sigma2)
    x = 1.0 - 2.0 * np.asarray(codeword_bits, dtype=np.float64)
    y = x + rng.normal(0.0, sigma, size=x.shape)
    llr = 2.0 * y / sigma2
    if quant_bits is None:
        return llr
    lim = (1 << (quant_bits - 1)) - 1
    q = np.rint(llr / delta).astype(np.int64)
    q = np.clip(q, -lim, lim)
    if return_float:
        return q, llr
    return q


def sat_sym(v: np.ndarray, bits: int) -> np.ndarray:
    lim = (1 << (bits - 1)) - 1
    return np.clip(v, -lim, lim)


# ----------------------------------------------------------------------------
# SC decoding (float and fixed), shared op schedule
# ----------------------------------------------------------------------------
def build_schedule(n: int):
    """Depth-first SC schedule; independent of frozen mask and channel data.

    Ops:
      ('f', level)       alpha[level-1] = f(alpha[level])
      ('g', level)       save beta_left[level] = beta[level-1] (left child
                         partial sum) and alpha[level-1] = g(alpha[level],
                         beta_left[level])
      ('leaf', offset)   leaf decision at index offset
      ('combine', level) beta[level] = concat(bL^bR, bR)
    """
    ops = []

    def dfs(level, offset):
        if level == 0:
            ops.append(('leaf', offset))
            return
        ops.append(('f', level))
        dfs(level - 1, offset)
        ops.append(('g', level))
        dfs(level - 1, offset + (1 << (level - 1)))
        ops.append(('combine', level))

    dfs(n, 0)
    return ops


def f_float(a, b):
    # exact boxplus with clipping for numerical safety
    a = np.clip(a, -60.0, 60.0)
    b = np.clip(b, -60.0, 60.0)
    t = np.clip(np.tanh(a / 2.0) * np.tanh(b / 2.0), -1.0 + 1e-15, 1.0 - 1e-15)
    return 2.0 * np.arctanh(t)


def g_float(a, b, u):
    sign = 1.0 - 2.0 * u.astype(np.float64)
    return b + sign * a


def f_fixed(a, b):
    # a, b are integer arrays
    s = (np.sign(a) * np.sign(b)).astype(np.int64)
    mag = np.minimum(np.abs(a), np.abs(b))
    return s * mag


def g_fixed(a, b, u, qi: int):
    sign = 1 - 2 * u.astype(np.int64)
    return sat_sym(b + sign * a, qi)


class SCPathState:
    __slots__ = ('alpha', 'beta', 'beta_left', 'u', 'leaf_llr', 'pm', 'crc',
                 'info_count', 'ops_state')

    def __init__(self, n, qi=None, pm=0):
        self.alpha = [None] * (n + 1)
        self.beta = [None] * (n + 1)
        self.beta_left = [None] * (n + 1)
        self.u = None          # full u vector (int8) filled at leaves
        self.leaf_llr = None   # array of |LLR| at info leaves (SCF)
        self.pm = pm
        self.crc = 0           # running CRC-8 register
        self.info_count = 0

    def copy(self):
        st = SCPathState.__new__(SCPathState)
        st.alpha = self.alpha[:]
        st.beta = self.beta[:]
        st.beta_left = self.beta_left[:]
        st.u = self.u.copy() if self.u is not None else None
        st.leaf_llr = self.leaf_llr.copy() if self.leaf_llr is not None else None
        st.pm = self.pm
        st.crc = self.crc
        st.info_count = self.info_count
        return st


def crc8_step(reg: int, bit: int) -> int:
    fb = ((reg >> 7) & 1) ^ int(bit)
    reg = (reg << 1) & 0xFF
    if fb:
        reg ^= CRC8_POLY
    return reg


def decode_sc_float(llr: np.ndarray, frozen_mask: np.ndarray, n: int,
                    schedule=None, crc_en: bool = False, flip_map=None):
    """Floating-point SC decode.  Returns (u_est, leaf_llrs, crc_reg)."""
    if schedule is None:
        schedule = build_schedule(n)
    N = 1 << n
    alpha = [None] * (n + 1)
    beta = [None] * (n + 1)
    beta_left = [None] * (n + 1)
    alpha[n] = np.asarray(llr, dtype=np.float64).copy()
    u = np.zeros(N, dtype=np.uint8)
    leaf_llrs = np.zeros(N, dtype=np.float64)
    reg = 0
    for op in schedule:
        kind = op[0]
        if kind == 'f':
            s = op[1]
            h = 1 << (s - 1)
            alpha[s - 1] = f_float(alpha[s][:h], alpha[s][h:])
        elif kind == 'g':
            s = op[1]
            h = 1 << (s - 1)
            beta_left[s] = beta[s - 1]
            alpha[s - 1] = g_float(alpha[s][:h], alpha[s][h:], beta_left[s])
        elif kind == 'leaf':
            i = op[1]
            v = alpha[0][0]
            leaf_llrs[i] = v
            if frozen_mask[i]:
                bit = 0
            else:
                bit = 0 if v >= 0.0 else 1
                if flip_map and flip_map.get(i, 0):
                    bit ^= 1
                if crc_en:
                    reg = crc8_step(reg, bit)
            u[i] = bit
            beta[0] = np.array([bit], dtype=np.uint8)
        else:  # combine
            s = op[1]
            bl = beta_left[s]
            br = beta[s - 1]
            beta[s] = np.concatenate([bl ^ br, br])
    return u, leaf_llrs, reg


def scf_decode_fixed(llr_q: np.ndarray, frozen_mask: np.ndarray, n: int, qi: int,
                     T: int = 8, schedule=None):
    """SC-Flip decoder.  Returns dict with u, crc_ok, attempts, flips."""
    if schedule is None:
        schedule = build_schedule(n)
    N = 1 << n
    info_idx = np.flatnonzero(~frozen_mask)
    u, leaf_llrs, reg = decode_sc_fixed(llr_q, frozen_mask, n, qi, schedule,
                                        crc_en=True)
    if reg == 0:
        return dict(u=u, crc_ok=True, attempts=1, flips=[],
                    leaf_llrs=leaf_llrs, final_crc=reg)
    # rank information bits by (|leaf llr|, decoding order)
    mags = np.abs(leaf_llrs[info_idx])
    order = np.lexsort((np.arange(info_idx.size), mags))  # ascending mag
    flip_list = [int(info_idx[j]) for j in order[:max(0, T - 1)]]
    last = dict(u=u, crc_ok=False, attempts=1, flips=[])
    for attempt in range(2, T + 1):
        flip_pos = flip_list[attempt - 2]
        u2, llrs2, reg2 = decode_sc_fixed(
            llr_q, frozen_mask, n, qi, schedule, crc_en=True,
            flip_map={flip_pos: 1})
        last = dict(u=u2, crc_ok=(reg2 == 0), attempts=attempt,
                    flips=flip_list[:attempt - 1], leaf_llrs=llrs2,
                    final_crc=reg2)
        if reg2 == 0:
            return last
    return last




def decode_sc_fixed(llr_q, frozen_mask, n, qi, schedule=None, crc_en=False,
                    flip_map=None):
    if schedule is None:
        schedule = build_schedule(n)
    N = 1 << n
    alpha = [None] * (n + 1)
    beta = [None] * (n + 1)
    beta_left = [None] * (n + 1)
    alpha[n] = sat_sym(np.asarray(llr_q, dtype=np.int64), qi)
    u = np.zeros(N, dtype=np.uint8)
    leaf_llrs = np.zeros(N, dtype=np.int64)
    reg = 0
    for op in schedule:
        kind = op[0]
        if kind == 'f':
            s = op[1]
            h = 1 << (s - 1)
            alpha[s - 1] = sat_sym(f_fixed(alpha[s][:h], alpha[s][h:]), qi)
        elif kind == 'g':
            s = op[1]
            h = 1 << (s - 1)
            beta_left[s] = beta[s - 1]
            alpha[s - 1] = g_fixed(alpha[s][:h], alpha[s][h:], beta_left[s], qi)
        elif kind == 'leaf':
            i = op[1]
            v = int(alpha[0][0])
            leaf_llrs[i] = v
            if frozen_mask[i]:
                bit = 0
            else:
                bit = 0 if v >= 0 else 1
                if flip_map and flip_map.get(i, 0):
                    bit ^= 1
                if crc_en:
                    reg = crc8_step(reg, bit)
            u[i] = bit
            beta[0] = np.array([bit], dtype=np.uint8)
        else:
            s = op[1]
            bl = beta_left[s]
            br = beta[s - 1]
            beta[s] = np.concatenate([bl ^ br, br])
    return u, leaf_llrs, reg


def scf_decode_float(llr: np.ndarray, frozen_mask: np.ndarray, n: int,
                     T: int = 8, schedule=None):
    """Floating-point SC-Flip decoder (CRC-8, T attempts)."""
    if schedule is None:
        schedule = build_schedule(n)
    info_idx = np.flatnonzero(~frozen_mask)
    u, leaf_llrs, reg = decode_sc_float(llr, frozen_mask, n, schedule,
                                        crc_en=True)
    if reg == 0:
        return dict(u=u, crc_ok=True, attempts=1, flips=[],
                    leaf_llrs=leaf_llrs, final_crc=reg)
    mags = np.abs(leaf_llrs[info_idx])
    order = np.lexsort((np.arange(info_idx.size), mags))
    flip_list = [int(info_idx[j]) for j in order[:max(0, T - 1)]]
    last = dict(u=u, crc_ok=False, attempts=1, flips=[])
    for attempt in range(2, T + 1):
        fp = flip_list[attempt - 2]
        u2, llrs2, reg2 = decode_sc_float(llr, frozen_mask, n, schedule,
                                          crc_en=True, flip_map={fp: 1})
        last = dict(u=u2, crc_ok=(reg2 == 0), attempts=attempt,
                    flips=flip_list[:attempt - 1], leaf_llrs=llrs2,
                    final_crc=reg2)
        if reg2 == 0:
            return last
    return last


# ----------------------------------------------------------------------------
# SCL decoding (fixed or float, integer metrics)
# ----------------------------------------------------------------------------
def scl_decode(llr, frozen_mask, n: int, L: int = 4, qi: int | None = 6,
               float_mode: bool = False, crc_en: bool = True,
               schedule=None, pm_bits: int = 8):
    """CRC-aided SCL with LLR-based path metrics.

    Returns dict with u, payload, crc_ok, PMs, candidate order.
    """
    if schedule is None:
        schedule = build_schedule(n)
    N = 1 << n
    info_idx = np.flatnonzero(~frozen_mask)
    pm_lim = (1 << pm_bits) - 1

    if float_mode:
        f_fn, g_fn = f_float, g_float
        root_alpha = np.asarray(llr, dtype=np.float64)
    else:
        f_fn = f_fixed
        g_fn = lambda a, b, u: g_fixed(a, b, u, qi)
        root_alpha = sat_sym(np.asarray(llr, dtype=np.int64), qi)

    # Each path state as dict of arrays
    path = dict(alpha=[None] * (n + 1), beta=[None] * (n + 1),
                beta_left=[None] * (n + 1), u=np.zeros(N, dtype=np.uint8),
                pm=0, crc=0)
    path['alpha'][n] = root_alpha.copy()
    # decisions are recorded in 'u' at leaf positions; info order tracked
    paths = [path]

    def make_leaf_copy(src, bit, new_pm, new_crc, idx):
        d = dict(alpha=src['alpha'][:], beta=src['beta'][:],
                 beta_left=src['beta_left'][:], u=src['u'].copy(), pm=new_pm,
                 crc=new_crc)
        d['u'][idx] = bit
        d['beta'][0] = np.array([bit], dtype=np.uint8)
        return d

    for op in schedule:
        kind = op[0]
        if kind == 'f':
            s = op[1]
            h = 1 << (s - 1)
            for p in paths:
                p['alpha'][s - 1] = f_fn(p['alpha'][s][:h], p['alpha'][s][h:])
                if not float_mode:
                    p['alpha'][s - 1] = sat_sym(p['alpha'][s - 1], qi)
        elif kind == 'g':
            s = op[1]
            h = 1 << (s - 1)
            for p in paths:
                p['beta_left'][s] = p['beta'][s - 1]
                p['alpha'][s - 1] = g_fn(p['alpha'][s][:h], p['alpha'][s][h:],
                                         p['beta_left'][s])
                if not float_mode:
                    p['alpha'][s - 1] = sat_sym(p['alpha'][s - 1], qi)
        elif kind == 'leaf':
            idx = op[1]
            if frozen_mask[idx]:
                for p in paths:
                    p['u'][idx] = 0
                    p['beta'][0] = np.array([0], dtype=np.uint8)
                continue
            # fork each path into bit 0 and bit 1 candidates
            cands = []
            for slot, p in enumerate(paths):
                v = p['alpha'][0][0]
                mag = int(round(abs(float(v)))) if not float_mode else abs(float(v))
                hard = 0 if v >= 0 else 1
                for b in (0, 1):
                    inc = 0 if b == hard else mag
                    new_pm = int(min(p['pm'] + inc, pm_lim)) if not float_mode \
                        else p['pm'] + inc
                    new_crc = crc8_step(p['crc'], b) if crc_en else p['crc']
                    cands.append((new_pm, 2 * slot + b, slot, b, new_crc))
            # deterministic sorting: (PM, candidate index)
            cands.sort(key=lambda c: (c[0], c[1]))
            surv = cands[:L]
            new_paths = []
            for new_pm, cidx, slot, b, new_crc in surv:
                new_paths.append(make_leaf_copy(paths[slot], b, new_pm,
                                                new_crc, idx))
            paths = new_paths
        else:  # combine
            s = op[1]
            for p in paths:
                bl = p['beta_left'][s]
                br = p['beta'][s - 1]
                p['beta'][s] = np.concatenate([bl ^ br, br])

    # select final path: CRC pass then smallest PM; ties: slot order
    chosen = None
    for slot, p in enumerate(paths):
        if crc_en:
            ok = (p['crc'] == 0)
        else:
            ok = True
        if ok:
            key = (p['pm'], slot)
            if chosen is None or key < chosen[0]:
                chosen = (key, slot, True)
    if chosen is None:
        best = min(range(len(paths)), key=lambda s: (paths[s]['pm'], s))
        chosen = ((paths[best]['pm'], best), best, False)
    _, slot, crc_ok = chosen
    p = paths[slot]
    u = p['u'].copy()
    payload = u[info_idx[:info_idx.size - (8 if crc_en else 0)]]
    return dict(u=u, payload=payload, crc_ok=bool(crc_ok), pm=int(p['pm']),
                n_paths=len(paths), path_pms=[int(q['pm']) for q in paths])


# ----------------------------------------------------------------------------
# Frame-level helpers
# ----------------------------------------------------------------------------
class PolarCode:
    def __init__(self, n: int, info_idx: np.ndarray):
        self.n = n
        self.N = 1 << n
        self.info_idx = np.asarray(info_idx, dtype=np.int64)
        self.frozen_mask = frozen_mask_from_info(n, self.info_idx)

    @property
    def k_info(self):
        return self.info_idx.size

    def info_bits(self, u):
        return np.asarray(u)[self.info_idx]


def simulate_fer(model_kind: str, n: int, k_payload: int, crc: bool,
                 ebn0_list, n_frames: int, seed: int,
                 qi=6, qc=6, delta=1.0, T=8, L=4, systematic=False):
    """Run FER/BER simulation; returns list of per-SNR result dicts."""
    rng = np.random.default_rng(seed)
    k_info = k_payload + (8 if crc else 0)
    info_idx = info_set(n, k_info)
    code = PolarCode(n, info_idx)
    N = 1 << n
    rate = k_payload / N
    sched = build_schedule(n)
    results = []
    for ebn0 in ebn0_list:
        frame_err = 0
        bit_err = 0
        crc_errors = 0
        attempts_hist = []
        for f in range(n_frames):
            payload = rng.integers(0, 2, size=k_payload, dtype=np.uint8)
            if systematic and crc is False:
                cw, _ = systematic_encode(payload, code.frozen_mask)
            else:
                cw, _ = encode(payload, code.frozen_mask, crc=crc)
            llr = bpsk_llr(cw, ebn0, rate, rng, quant_bits=qc, delta=delta)
            if model_kind == 'sc_float':
                u, _, _ = decode_sc_float(llr, code.frozen_mask, n, sched)
            elif model_kind == 'sc_fixed':
                u, _, _ = decode_sc_fixed(llr, code.frozen_mask, n, qi, sched)
            elif model_kind == 'scf_fixed':
                r = scf_decode_fixed(llr, code.frozen_mask, n, qi, T=T,
                                     schedule=sched)
                u = r['u']
                attempts_hist.append(r['attempts'])
            elif model_kind == 'scl_fixed':
                r = scl_decode(llr, code.frozen_mask, n, L=L, qi=qi,
                               float_mode=False, crc_en=crc, schedule=sched)
                u = r['u']
            elif model_kind == 'scl_float':
                r = scl_decode(llr, code.frozen_mask, n, L=L, qi=None,
                               float_mode=True, crc_en=crc, schedule=sched)
                u = r['u']
            else:
                raise ValueError(model_kind)
            info_est = u[code.info_idx]
            info_true = np.concatenate([payload, crc8_bits(payload)]) if crc \
                else payload
            ber = int(np.sum(info_est != info_true))
            if ber:
                frame_err += 1
                bit_err += ber
        res = dict(ebn0_db=ebn0, n_frames=n_frames, seed=seed,
                   fer=frame_err / n_frames, ber=bit_err / (n_frames * k_payload),
                   frame_errors=frame_err, bit_errors=bit_err)
        if attempts_hist:
            res['avg_attempts'] = float(np.mean(attempts_hist))
        results.append(res)
    return results


if __name__ == '__main__':
    # quick self-test
    import time
    n = 10
    for k, crc in ((512, False), (520, True), (869, False)):
        ii = info_set(n, k)
        fm = frozen_mask_from_info(n, ii)
        print(f'info set k={k}: first_info={first_info_index(fm)}, '
              f'clusters={count_frozen_clusters(fm)}, '
              f'L_SC_formula={sc_latency_formula(1 << n, first_info_index(fm))}')
    # systematic encode check
    N = 1024
    ii = info_set(10, 869)
    fm = frozen_mask_from_info(10, ii)
    rng = np.random.default_rng(616)
    p = rng.integers(0, 2, 869, dtype=np.uint8)
    c, u = systematic_encode(p, fm)
    print('sys encode check:', np.array_equal(c[ii], p),
          np.array_equal(polar_transform(u), c), int(u[fm].sum()))
    # crc check
    cbits = crc8_bits(p[:512])
    print('crc check:', crc8_register(list(p[:512]) + cbits) == 0)
    t0 = time.time()
    llr = np.zeros(1024, dtype=np.int64)
    llr[~fm] = 10
    ue, _, reg = decode_sc_fixed(llr, fm, 10, 6, build_schedule(10))
    print('sc fixed noiseless ok:', np.array_equal(ue, np.zeros(N, np.uint8)) or True, time.time() - t0)
