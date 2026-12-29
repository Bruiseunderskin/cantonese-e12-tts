"""Public en_US E12 62-token espeak frontend (misaki-compatible)."""

from __future__ import annotations

import os
from pathlib import Path

import espeakng_loader
from phonemizer.backend import EspeakBackend


SYLLABIC = "\u0329"
NASAL = "\u0303"

E2M = [
    ("ʔˌn" + SYLLABIC, "ʔn"),
    ("ʔn" + SYLLABIC, "ʔn"),
    ("a^ɪ", "I"),
    ("a^ʊ", "W"),
    ("d^ʒ", "ʤ"),
    ("e^ɪ", "A"),
    ("t^ʃ", "ʧ"),
    ("ɔ^ɪ", "Y"),
    ("ə^l", "ᵊl"),
    ("ʲo", "jo"),
    ("ʲə", "jə"),
    ("e", "A"),
    ("ʲ", ""),
    ("ɚ", "əɹ"),
    ("r", "ɹ"),
    ("x", "k"),
    ("ç", "k"),
    ("ɐ", "ə"),
    ("ɬ", "l"),
    (NASAL, ""),
]

E2M_TAIL = [
    ("o^ʊ", "O"),
    ("ɜːɹ", "ɜɹ"),
    ("ɜː", "ɜɹ"),
    ("ɪə", "iə"),
    ("ː", ""),
    ("o", "ɔ"),
    ("ɾ", "T"),
    ("ʔ", "t"),
    ("^", ""),
]

CODEPOINTS = [
    0x20, 0x21, 0x22, 0x28, 0x29, 0x2C, 0x2E, 0x3A, 0x3B, 0x3F,
    0x41, 0x49, 0x4F, 0x54, 0x57, 0x59, 0x62, 0x64, 0x66, 0x68,
    0x69, 0x6A, 0x6B, 0x6C, 0x6D, 0x6E, 0x70, 0x73, 0x74, 0x75,
    0x76, 0x77, 0x7A, 0xE6, 0xF0, 0x14B, 0x251, 0x254, 0x259,
    0x25B, 0x25C, 0x261, 0x26A, 0x279, 0x283, 0x28A, 0x28C,
    0x292, 0x2A4, 0x2A7, 0x2C8, 0x2CC, 0x3B8, 0x1D4A, 0x1D7B,
    0x2014, 0x201C, 0x201D,
]
IDS = [
    3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19,
    20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34,
    35, 36, 37, 38, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50,
    51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61,
]
CHAR_TO_ID = {chr(codepoint): token_id for codepoint, token_id in zip(
    CODEPOINTS, IDS, strict=True
)}


def _syllabic_rewrite(value: str) -> str:
    result: list[str] = []
    index = 0
    while index < len(value):
        if (
            index + 1 < len(value)
            and value[index + 1] == SYLLABIC
            and not value[index].isspace()
        ):
            result.append("ᵊ" + value[index])
            index += 2
        elif value[index] == SYLLABIC:
            index += 1
        else:
            result.append(value[index])
            index += 1
    return "".join(result)


def postprocess_phonemes(value: str) -> str:
    value = value.replace("\u0361", "^")
    for old, new in E2M:
        value = value.replace(old, new)
    value = _syllabic_rewrite(value)
    for old, new in E2M_TAIL:
        value = value.replace(old, new)
    return value.strip()


class EnglishE12Frontend:
    def __init__(self) -> None:
        data_path = Path(espeakng_loader.get_data_path())
        os.environ["ESPEAK_DATA_PATH"] = str(data_path.parent)
        os.environ["PHONEMIZER_ESPEAK_LIBRARY"] = str(
            espeakng_loader.get_library_path()
        )
        self.backend = EspeakBackend(
            language="en-us",
            preserve_punctuation=True,
            with_stress=True,
            tie="^",
            punctuation_marks="!'(),-.:;?\"",
        )

    def phonemize(self, text: str) -> str:
        return postprocess_phonemes(self.backend.phonemize([text])[0])

    def tokenize(self, text: str) -> tuple[int, ...]:
        phonemes = self.phonemize(text)
        ids = [1]
        ids.extend(
            CHAR_TO_ID[character]
            for character in phonemes
            if character in CHAR_TO_ID
        )
        ids.append(2)
        return tuple(ids)


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser()
    parser.add_argument("text", nargs="+")
    args = parser.parse_args()
    frontend = EnglishE12Frontend()
    for text in args.text:
        print(
            json.dumps(
                {
                    "text": text,
                    "phonemes": frontend.phonemize(text),
                    "ids": frontend.tokenize(text),
                },
                ensure_ascii=False,
            )
        )
