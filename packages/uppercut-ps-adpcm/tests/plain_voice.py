"""
A second decoder, written from the published description of the sound chip and sharing nothing with the package. It
works sample by sample on a voice that moves through sound memory, as the hardware does.
"""

from __future__ import annotations

from fractions import Fraction
from math import floor


def plain_voice(memory: bytes, count: int) -> list[int]:
    """What a voice started at the first block gives, up to `count` samples, and then silence."""
    # The filters' two factors, as the documents give them in 64ths.
    recent: dict[int, Fraction] = {
        0: Fraction(0),
        1: Fraction(60, 64),
        2: Fraction(115, 64),
        3: Fraction(98, 64),
        4: Fraction(122, 64),
    }
    before: dict[int, Fraction] = {
        0: Fraction(0),
        1: Fraction(0),
        2: Fraction(-52, 64),
        3: Fraction(-55, 64),
        4: Fraction(-60, 64),
    }
    heard: list[int] = []
    last: int = 0
    last_but_one: int = 0
    address: int = 0
    repeat_address: int = -1
    is_on: bool = True
    while len(heard) < count:
        if not is_on:
            heard.append(0)
            continue
        header: int = memory[address]
        flags: int = memory[address + 1]
        if flags & 4:
            repeat_address = address
        for place in range(28):
            pair: int = memory[address + 2 + place // 2]
            nibble: int = pair >> 4 if place % 2 else pair % 16
            signed: int = nibble - 16 if nibble > 7 else nibble
            # The nibble is the top four bits of a 16-bit number, moved right by the header's low half.
            moved: int = floor(Fraction(signed * 4096, 2 ** (header % 16)))
            predicted: int = floor(last * recent[header >> 4] + last_but_one * before[header >> 4] + Fraction(1, 2))
            sample: int = max(-32768, min(32767, moved + predicted))
            heard.append(sample)
            last_but_one = last
            last = sample
        address += 16
        if flags & 1:
            is_on = bool(flags & 2)
            address = repeat_address
    return heard[:count]
