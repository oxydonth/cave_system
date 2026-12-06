"""AES-128 encryption in CBC mode, as OMS security mode 5 uses it, in plain Python.

The simulator image installs only what ``sim`` in ``pyproject.toml`` names, which has no
cryptography library, and the telegram source only ever encrypts a few dozen bytes every few
minutes. So the cipher is written out here after FIPS-197 (the AES standard: S-box, ShiftRows,
MixColumns and the key expansion for a 128-bit key) and NIST SP 800-38A (CBC, without padding: OMS
fills the plain text up to whole blocks with ``0x2F`` itself). Only encryption is needed;
wmbusmeters decrypts. ``tests/sim/test_wmbus_aes.py`` checks it against the standard's own example
and against the ``cryptography`` package that Home Assistant installs in the development
environment.
"""

from typing import Final

BLOCK: Final = 16


def _xtime(value: int) -> int:
    """Multiplication by x (that is, by 2) in AES's field GF(2^8)."""
    value <<= 1
    return (value ^ 0x11B) if value & 0x100 else value


def _multiply(a: int, b: int) -> int:
    product = 0
    while b:
        if b & 1:
            product ^= a
        a = _xtime(a)
        b >>= 1
    return product


def _sbox() -> tuple[int, ...]:
    """The S-box of FIPS-197 section 5.1.1: the multiplicative inverse, then the affine map."""
    box = [0] * 256
    for value in range(256):
        inverse = 0
        if value:
            inverse = next(c for c in range(1, 256) if _multiply(value, c) == 1)
        result = inverse
        for shift in range(1, 5):
            result ^= ((inverse << shift) | (inverse >> (8 - shift))) & 0xFF
        box[value] = result ^ 0x63
    return tuple(box)


SBOX: Final = _sbox()


def _expand(key: bytes) -> list[list[int]]:
    """The eleven round keys of a 128-bit key (FIPS-197 section 5.2), 16 bytes each."""
    if len(key) != BLOCK:
        raise ValueError("an AES-128 key has 16 bytes")
    words = [list(key[i : i + 4]) for i in range(0, BLOCK, 4)]
    constant = 1
    for index in range(4, 44):
        word = list(words[index - 1])
        if index % 4 == 0:
            word = [SBOX[b] for b in word[1:] + word[:1]]
            word[0] ^= constant
            constant = _xtime(constant)
        words.append([a ^ b for a, b in zip(words[index - 4], word, strict=True)])
    return [
        [b for word in words[round_ * 4 : round_ * 4 + 4] for b in word] for round_ in range(11)
    ]


def _mix(column: list[int]) -> list[int]:
    a0, a1, a2, a3 = column
    return [
        _xtime(a0) ^ _xtime(a1) ^ a1 ^ a2 ^ a3,
        a0 ^ _xtime(a1) ^ _xtime(a2) ^ a2 ^ a3,
        a0 ^ a1 ^ _xtime(a2) ^ _xtime(a3) ^ a3,
        _xtime(a0) ^ a0 ^ a1 ^ a2 ^ _xtime(a3),
    ]


def encrypt_block(key: bytes, block: bytes) -> bytes:
    """One 16-byte block encrypted with ``key`` (FIPS-197 section 5.1)."""
    if len(block) != BLOCK:
        raise ValueError("an AES block has 16 bytes")
    keys = _expand(key)
    state = [b ^ k for b, k in zip(block, keys[0], strict=True)]
    for round_ in range(1, 11):
        state = [SBOX[b] for b in state]
        # The state is column by column: byte r of column c is state[4 * c + r]. ShiftRows moves
        # row r left by r columns.
        state = [state[(4 * (c + r)) % 16 + r] for c in range(4) for r in range(4)]
        if round_ != 10:
            state = [b for c in range(4) for b in _mix(state[4 * c : 4 * c + 4])]
        state = [b ^ k for b, k in zip(state, keys[round_], strict=True)]
    return bytes(state)


def encrypt_cbc(key: bytes, iv: bytes, plain: bytes) -> bytes:
    """``plain`` (whole blocks) encrypted in CBC mode with ``key`` and ``iv``."""
    if len(iv) != BLOCK:
        raise ValueError("the initialisation vector has 16 bytes")
    if len(plain) % BLOCK:
        raise ValueError("CBC without padding takes whole 16-byte blocks")
    out = bytearray()
    previous = iv
    for start in range(0, len(plain), BLOCK):
        chunk = bytes(a ^ b for a, b in zip(plain[start : start + BLOCK], previous, strict=True))
        previous = encrypt_block(key, chunk)
        out += previous
    return bytes(out)
