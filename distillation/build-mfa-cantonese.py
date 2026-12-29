"""Build a small MFA corpus and Jyutping phone dictionary from clean rows."""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

import ToJyutping

from cantonese_frontend import CantoneseFrontend


HANZI = re.compile(r"[\u3400-\u9fff]")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--audio-dir", type=Path, required=True)
    parser.add_argument("--corpus-output", type=Path, required=True)
    parser.add_argument("--dictionary-output", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=300)
    parser.add_argument("--max-characters", type=int, default=25)
    parser.add_argument("--exclude-corpus-dir", type=Path)
    args = parser.parse_args()

    rows = json.loads(args.manifest.read_text(encoding="utf-8"))
    frontend = CantoneseFrontend()
    dictionary: dict[str, set[tuple[str, ...]]] = {}
    selected = 0
    args.corpus_output.mkdir(parents=True, exist_ok=True)
    for row in rows:
        if (
            args.exclude_corpus_dir is not None
            and (
                args.exclude_corpus_dir / f"{row['row_id']}.lab"
            ).is_file()
        ):
            continue
        text = str(row.get("text") or "")
        characters = HANZI.findall(text)
        if not characters or len(characters) > args.max_characters:
            continue
        audio = args.audio_dir / f"{row['row_id']}.flac"
        if not audio.is_file():
            continue
        pronunciations = [
            (character, jyutping)
            for character, jyutping in ToJyutping.get_jyutping_list(text)
            if jyutping
        ]
        if len(pronunciations) != len(characters):
            continue
        phones_for_row: list[tuple[str, ...]] = []
        valid = True
        for character, jyutping in pronunciations:
            if not jyutping:
                valid = False
                break
            onset, final, _tone = frontend.split_jyutping(jyutping)
            phones = (onset, final)
            phones_for_row.append(phones)
            dictionary.setdefault(character, set()).add(phones)
        if not valid:
            continue

        lab_path = args.corpus_output / f"{row['row_id']}.lab"
        lab_path.write_text(" ".join(characters) + "\n", encoding="utf-8")
        link_path = args.corpus_output / f"{row['row_id']}.flac"
        if not link_path.exists():
            try:
                os.link(audio, link_path)
            except OSError:
                # Fall back to copying when the filesystem does not support links.
                link_path.write_bytes(audio.read_bytes())
        selected += 1
        if selected >= args.limit:
            break

    args.dictionary_output.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for character in sorted(dictionary):
        for phones in sorted(dictionary[character]):
            lines.append(character + "\t" + " ".join(phones))
    args.dictionary_output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "rows": selected,
                "dictionary_words": len(dictionary),
                "dictionary_lines": len(lines),
                "corpus_output": str(args.corpus_output),
                "dictionary_output": str(args.dictionary_output),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
