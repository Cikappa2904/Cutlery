"""Converting a Premiere Pro project (.prproj) so an older Premiere can open it.

How it works (approach of the open-source prem-down project by Luis Gómez
Gutiérrez, MIT license: https://github.com/lucuma13/prem-down; rewritten here
in Python):

1. The project version is the Version attribute of <Project ObjectID="1" ...>.
   Premiere refuses projects with a version higher than its own, so the
   number is lowered to the target release's.
2. Since 2026 (version 44 and up) Premiere writes a "leaner" project: many
   <VideoComponentParam> (one parameter of a video effect) no longer contain
   <LowerBound> and <UpperBound>. Premiere 2025 and older expect them and call
   the project damaged without them. They are added back with neutral values
   ("false" / "true") that mean "no explicit limit": they are NOT the real
   limits, the older Premiere uses each effect's own defaults.
   The Lumetri Color selector is the only exception, with a numeric upper bound.

Everything else in the file is left byte for byte as it was. The result is
checked before it is returned: it must parse as XML, read back the new
version, and a second pass must find nothing more to add.
"""
import gzip
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

# Project version written by each Premiere release (sources: prem-down's table,
# matching the tables published by several downgrade tools; 44 was written
# only by 25.6, never by a whole release).
RELEASES = {
    46: "2027", 45: "2026", 44: "2025 (25.6)", 43: "2025", 42: "2024", 41: "2023",
    40: "2022", 39: "2021", 38: "2020.1", 37: "2020", 36: "CC 2019.1", 35: "CC 2019",
    34: "CC 2018.1", 33: "CC 2018", 32: "CC 2017",
}

# Last version that writes the full ("dense") project: older versions need it.
LAST_DENSE_VERSION = 43

PROJECT_VERSION = re.compile(r'(<Project ObjectID="1"[^>]*\bVersion=")(\d+)(")')
VIDEO_PARAM = re.compile(
    r'<VideoComponentParam[ \t\r\n][^>]*\bVersion="\d+"[^>]*>.*?</VideoComponentParam>', re.S)
CLASS_ID = re.compile(r'\bClassID="([^"]+)"')
CHILD_SEPARATOR = re.compile(r'>(\r?\n[ \t]*)<')
CLOSING = re.compile(r'(\s*)</VideoComponentParam>$')

NEUTRAL_VALUES = {"LowerBound": "false", "UpperBound": "true"}
LUMETRI_SELECTOR = "0fde4e9f-f895-4ba3-b0fe-9a6feafda583"
SPECIAL_VALUES = {(LUMETRI_SELECTOR, "UpperBound"): "18446744073709551615"}


class ConversionError(Exception):
    """args[0] is a short code: invalid, no_version, not_older, check_failed."""


@dataclass
class ConversionResult:
    data: bytes             # the converted file, ready to be written
    source_version: int
    target_version: int
    fields_added: int       # LowerBound/UpperBound added back
    params_fixed: int       # effect parameters that received at least one


def release_name(version: int) -> str:
    return RELEASES.get(version, f"? ({version})")


def read_version(data: bytes) -> int:
    """Project version of a .prproj file's bytes (gzip or plain XML)."""
    return int(_project_version(_unpack(data)[0]).group(2))


def _unpack(data: bytes):
    """Returns (xml text, gzip header or None)."""
    header = None
    if data[:2] == b"\x1f\x8b":
        header = data[:10]
        data = gzip.decompress(data)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ConversionError("invalid")
    if "<PremiereData" not in text[:500]:
        raise ConversionError("invalid")
    return text, header


def _pack(text: str, header) -> bytes:
    raw = text.encode("utf-8")
    if header is None:
        return raw  # the original was plain XML: keep it plain
    packed = bytearray(gzip.compress(raw, compresslevel=9, mtime=0))
    packed[8:10] = header[8:10]  # same "extra flags" and OS byte as Premiere wrote
    return bytes(packed)


def _project_version(text: str):
    matches = list(PROJECT_VERSION.finditer(text))
    if len(matches) != 1:
        raise ConversionError("no_version")
    return matches[0]


def _add_missing_bounds(param: str):
    """Returns (new text, number of fields added) for one <VideoComponentParam>."""
    missing = [field for field in NEUTRAL_VALUES if f"<{field}>" not in param]
    if not missing:
        return param, 0
    opening_tag = param[:param.index(">")]
    class_match = CLASS_ID.search(opening_tag)
    class_id = class_match.group(1) if class_match else ""
    closing = CLOSING.search(param)
    # New lines get the same indentation as the parameter's other children
    child = CHILD_SEPARATOR.search(param)
    line_start = child.group(1) if child else closing.group(1) + "\t"
    added = "".join(
        f"{line_start}<{field}>{SPECIAL_VALUES.get((class_id, field), NEUTRAL_VALUES[field])}</{field}>"
        for field in missing)
    return param[:closing.start()] + added + param[closing.start():], len(missing)


def _add_all_missing_bounds(text: str):
    """Adds the missing bounds to every effect parameter.
    Returns (new text, fields added, parameters changed)."""
    fields_added = params_fixed = 0

    def fix(match):
        nonlocal fields_added, params_fixed
        param, added = _add_missing_bounds(match.group(0))
        if added:
            fields_added += added
            params_fixed += 1
        return param

    return VIDEO_PARAM.sub(fix, text), fields_added, params_fixed


def downgrade(data: bytes, target_version: int) -> ConversionResult:
    """Converts a project's bytes to `target_version`. Raises ConversionError."""
    text, header = _unpack(data)
    match = _project_version(text)
    source_version = int(match.group(2))
    if target_version >= source_version:
        raise ConversionError("not_older")
    # From a lean project (2026+) to a version that needs the full one
    needs_bounds = source_version > LAST_DENSE_VERSION >= target_version

    text = text[:match.start(2)] + str(target_version) + text[match.end(2):]
    fields_added = params_fixed = 0
    if needs_bounds:
        text, fields_added, params_fixed = _add_all_missing_bounds(text)

    # Checks before anything is written
    if int(_project_version(text).group(2)) != target_version:
        raise ConversionError("check_failed")
    if needs_bounds and _add_all_missing_bounds(text)[1]:
        raise ConversionError("check_failed")  # a second pass must find nothing left
    try:
        ET.fromstring(text.encode("utf-8"))
    except ET.ParseError:
        raise ConversionError("check_failed")

    return ConversionResult(_pack(text, header), source_version, target_version,
                            fields_added, params_fixed)
