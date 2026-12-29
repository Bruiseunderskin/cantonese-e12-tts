"""Frozen v1 Cantonese text-to-token frontend for E12 training and parity tests."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import cmudict
import ToJyutping


ROOT = Path(__file__).resolve().parent
INVENTORY_PATH = ROOT / "cantonese-token-inventory-v1.json"
MAX_TOKENS = 207

_LATIN_WORD = re.compile(r"[A-Za-z][A-Za-z0-9+#.'-]*")
_NUMBER = re.compile(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?(?![A-Za-z0-9])")
_PUNCTUATION = {
    ",": "<comma>",
    "，": "<comma>",
    ".": "<period>",
    "。": "<period>",
    "?": "<question>",
    "？": "<question>",
    "!": "<exclamation>",
    "！": "<exclamation>",
    ";": "<semicolon>",
    "；": "<semicolon>",
    ":": "<comma>",
    "：": "<comma>",
    "、": "<comma>",
}
_IGNORED = set(" \t\r\n\"'“”‘’()（）[]【】《》￼")


class FrontendError(ValueError):
    """Text cannot be represented by the frozen v1 token inventory."""


@dataclass(frozen=True)
class TokenizedUtterance:
    normalized_text: str
    token_ids: tuple[int, ...]
    token_texts: tuple[str, ...]


class CantoneseFrontend:
    def __init__(self, inventory_path: Path = INVENTORY_PATH) -> None:
        payload = json.loads(inventory_path.read_text(encoding="utf-8"))
        tokens = payload["tokens"]
        ids = [int(token["id"]) for token in tokens]
        if ids != list(range(len(tokens))):
            raise ValueError("token inventory IDs must be contiguous from zero")
        self.text_to_id = {token["text"]: int(token["id"]) for token in tokens}
        self.id_to_text = {int(token["id"]): token["text"] for token in tokens}
        self.onsets = {
            token["text"]
            for token in tokens
            if token["kind"] == "yue-onset" and token["text"] != "∅"
        }
        self.finals = {
            token["text"] for token in tokens if token["kind"] == "yue-final"
        }
        self.tones = {
            token["text"] for token in tokens if token["kind"] == "yue-tone"
        }
        self.onset_order = sorted(self.onsets, key=len, reverse=True)
        self._english = cmudict.dict()

    def _id(self, text: str) -> int:
        try:
            return self.text_to_id[text]
        except KeyError as exc:
            raise FrontendError(f"token missing from inventory: {text!r}") from exc

    def split_jyutping(self, syllable: str) -> tuple[str, str, str]:
        match = re.fullmatch(r"([a-z]+)([1-6])", syllable.strip().lower())
        if not match:
            raise FrontendError(f"not a toned Jyutping syllable: {syllable!r}")
        base, tone = match.groups()
        if base in {"m", "ng"}:
            return "∅", base, tone
        for onset in self.onset_order:
            if base.startswith(onset):
                final = base[len(onset) :]
                if final in self.finals:
                    return onset, final, tone
        if base in self.finals:
            return "∅", base, tone
        raise FrontendError(f"cannot decompose Jyutping syllable: {syllable!r}")

    def _number_words(self, value: str) -> str:
        if "." in value:
            integer, fraction = value.split(".", 1)
            digits = "零一二三四五六七八九"
            return (
                self._number_words(integer)
                + "點"
                + "".join(digits[int(digit)] for digit in fraction)
            )
        number = int(value)
        if number == 0:
            return "零"
        high, remainder = divmod(number, 10**8)
        middle, low = divmod(remainder, 10**4)
        parts: list[str] = []
        if high:
            parts.append(self._four_digit_chunk(high) + "億")
        if middle:
            if high and middle < 1000:
                parts.append("零")
            parts.append(self._four_digit_chunk(middle) + "萬")
        elif high and low:
            parts.append("零")
        if low:
            if (high or middle) and low < 1000:
                parts.append("零")
            parts.append(self._four_digit_chunk(low))
        return "".join(parts)

    @staticmethod
    def _four_digit_chunk(number: int) -> str:
        if 10 <= number < 20:
            return "十" + (digits := "零一二三四五六七八九")[number % 10].rstrip("零")
        digits = "零一二三四五六七八九"
        units = ("千", "百", "十", "")
        result: list[str] = []
        pending_zero = False
        for divisor, unit in ((1000, "千"), (100, "百"), (10, "十"), (1, "")):
            digit, number = divmod(number, divisor)
            if digit:
                if pending_zero and result:
                    result.append("零")
                result.append(digits[digit] + unit)
                pending_zero = False
            elif result:
                pending_zero = True
        return "".join(result)

    def normalize(self, text: str) -> str:
        value = unicodedata.normalize("NFKC", text).strip()
        value = _NUMBER.sub(lambda match: self._number_words(match.group(0)), value)
        return value

    def _english_tokens(self, word: str) -> list[str]:
        lookup = re.sub(r"[^a-z0-9']", "", word.lower())
        pronunciations = self._english.get(lookup)
        if not pronunciations:
            # Unknown acronyms/identifiers are spelled one ASCII letter at a time.
            letters: list[str] = []
            for character in re.sub(r"[^a-z]", "", lookup):
                choices = self._english.get(character)
                if not choices:
                    raise FrontendError(f"cannot pronounce English token: {word!r}")
                letters.extend(self._strip_stress(phone) for phone in choices[0])
            phones = letters
        else:
            phones = [self._strip_stress(phone) for phone in pronunciations[0]]
        return ["<en>", *[f"en:{phone}" for phone in phones], "<word>"]

    @staticmethod
    def _strip_stress(phone: str) -> str:
        return re.sub(r"[012]$", "", phone)

    def _chinese_tokens(self, character: str, jyutping: str | None) -> list[str]:
        if not jyutping:
            raise FrontendError(f"no Cantonese pronunciation for character: {character!r}")
        onset, final, tone = self.split_jyutping(jyutping)
        return [onset, final, tone, "<syllable>"]

    def tokenize(self, text: str) -> TokenizedUtterance:
        normalized = self.normalize(text)
        if not normalized:
            raise FrontendError("empty text")

        token_texts: list[str] = ["<bos>"]
        cursor = 0
        length = len(normalized)
        cjk_punctuation = "".join(_PUNCTUATION)
        while cursor < length:
            character = normalized[cursor]
            if character in _IGNORED:
                cursor += 1
                continue
            if character in _PUNCTUATION:
                token_texts.append(_PUNCTUATION[character])
                cursor += 1
                continue
            latin = _LATIN_WORD.match(normalized, cursor)
            if latin:
                token_texts.extend(self._english_tokens(latin.group(0)))
                cursor = latin.end()
                continue

            # Batch the contiguous non-ASCII segment up to punctuation/Latin so
            # ToJyutping can apply phrase-aware pronunciation where available.
            end = cursor + 1
            while end < length:
                next_character = normalized[end]
                if (
                    next_character.isascii()
                    or next_character in _IGNORED
                    or next_character in _PUNCTUATION
                ):
                    break
                end += 1
            segment = normalized[cursor:end]
            pairs = ToJyutping.get_jyutping_list(segment)
            if len(pairs) != len(segment):
                raise FrontendError(
                    f"ToJyutping returned {len(pairs)} readings for {len(segment)} chars"
                )
            for hanzi, jyutping in pairs:
                token_texts.extend(self._chinese_tokens(hanzi, jyutping))
            cursor = end
        token_texts.append("<eos>")

        if len(token_texts) > MAX_TOKENS:
            raise FrontendError(
                f"tokenized utterance has {len(token_texts)} tokens; max is {MAX_TOKENS}"
            )
        ids = tuple(self._id(token) for token in token_texts)
        return TokenizedUtterance(normalized, ids, tuple(token_texts))

    def decode(self, token_ids: Iterable[int]) -> tuple[str, ...]:
        try:
            return tuple(self.id_to_text[int(token)] for token in token_ids)
        except KeyError as exc:
            raise FrontendError(f"unknown token ID: {exc.args[0]}") from exc


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Tokenize Cantonese text")
    parser.add_argument("text", nargs="+")
    args = parser.parse_args()
    frontend = CantoneseFrontend()
    for text in args.text:
        result = frontend.tokenize(text)
        print(
            json.dumps(
                {
                    "text": text,
                    "normalized": result.normalized_text,
                    "count": len(result.token_ids),
                    "ids": result.token_ids,
                    "tokens": result.token_texts,
                },
                ensure_ascii=False,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
