#!/usr/bin/env python3
"""Replace machine-specific build paths with stable delivery placeholders."""

from __future__ import annotations

import argparse
import pathlib


def canonicalize_text(text: str, replacements: list[tuple[str, str]]) -> str:
    for source, placeholder in sorted(replacements, key=lambda item: len(item[0]), reverse=True):
        if not source.startswith("/") or "\n" in source:
            raise ValueError("source paths must be absolute single-line paths")
        if not placeholder.startswith("/") or "\n" in placeholder:
            raise ValueError("placeholders must be absolute single-line paths")
        if source not in text:
            raise ValueError(f"expected build path is absent: {source}")
        text = text.replace(source, placeholder)
    return text


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=pathlib.Path)
    parser.add_argument("output", type=pathlib.Path)
    parser.add_argument(
        "--replace",
        action="append",
        nargs=2,
        metavar=("SOURCE", "PLACEHOLDER"),
        required=True,
    )
    args = parser.parse_args()

    text = args.input.read_text(encoding="utf-8")
    canonical = canonicalize_text(text, [tuple(value) for value in args.replace])
    args.output.write_text(canonical, encoding="utf-8")


if __name__ == "__main__":
    main()
