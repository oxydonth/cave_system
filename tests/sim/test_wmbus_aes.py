"""The simulator's AES-128 (cave_sim.wmbus.aes), which encrypts the allocators' telegrams in OMS
security mode 5 (work package 30): against the standard's own example and against the
``cryptography`` package that Home Assistant installs in the development environment."""

from __future__ import annotations

import os

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from cave_sim.wmbus.aes import SBOX, encrypt_block, encrypt_cbc


def test_the_example_of_fips_197_appendix_c1():
    key = bytes(range(16))
    plain = bytes.fromhex("00112233445566778899aabbccddeeff")

    assert encrypt_block(key, plain).hex() == "69c4e0d86a7b0430d8cdb78070b4c55a"


def test_the_s_box_is_the_standards():
    # FIPS-197 figure 7: the first and last entries and two in between.
    assert (SBOX[0x00], SBOX[0x01], SBOX[0x53], SBOX[0xFF]) == (0x63, 0x7C, 0xED, 0x16)


@pytest.mark.parametrize("blocks", [1, 2, 3])
def test_cbc_agrees_with_the_cryptography_package(blocks):
    for _ in range(20):
        key, iv = os.urandom(16), os.urandom(16)
        plain = os.urandom(16 * blocks)
        encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        expected = encryptor.update(plain) + encryptor.finalize()

        assert encrypt_cbc(key, iv, plain) == expected


def test_cbc_refuses_what_oms_never_sends():
    with pytest.raises(ValueError, match="whole 16-byte blocks"):
        encrypt_cbc(bytes(16), bytes(16), bytes(17))
    with pytest.raises(ValueError, match="16 bytes"):
        encrypt_cbc(bytes(15), bytes(16), bytes(16))
    with pytest.raises(ValueError, match="initialisation vector"):
        encrypt_cbc(bytes(16), bytes(8), bytes(16))
