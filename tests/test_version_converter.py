"""Tests for core.prproj_downgrade and the version_converter tool."""
import src_path  # noqa: F401  (makes ../src importable)
import gzip
import tempfile
import unittest
from pathlib import Path

from core import i18n
from core.base_tool import RunContext
from core.prproj_downgrade import ConversionError, downgrade, read_version
from tools.version_converter import VersionConverter

LUMETRI = "0fde4e9f-f895-4ba3-b0fe-9a6feafda583"

PROJECT = """<?xml version="1.0" encoding="UTF-8" ?>
<PremiereData Version="3">
\t<Project ObjectRef="1"/>
\t<Project ObjectID="1" ClassID="62ad66dd-0dcd-42da-a660-6d8fbde94876" Version="{version}">
\t\t<Node Version="1"/>
\t</Project>
\t<VideoComponentParam ObjectID="10" ClassID="aaa" Version="10">
\t\t<Name>Opacity</Name>
\t\t<ParameterID>1</ParameterID>
\t</VideoComponentParam>
\t<VideoComponentParam ObjectID="11" ClassID="bbb" Version="10">
\t\t<Name>Transform</Name>
\t\t<UpperBound>false</UpperBound>
\t</VideoComponentParam>
\t<VideoComponentParam ObjectID="12" ClassID="ccc" Version="10">
\t\t<Name>Scale</Name>
\t\t<LowerBound>0</LowerBound>
\t\t<UpperBound>4000</UpperBound>
\t</VideoComponentParam>
\t<VideoComponentParam ObjectID="13" ClassID="{lumetri}" Version="10">
\t\t<Name>Selector</Name>
\t</VideoComponentParam>
</PremiereData>
"""


def project_bytes(version=46, compressed=True) -> bytes:
    xml = PROJECT.format(version=version, lumetri=LUMETRI).encode("utf-8")
    return gzip.compress(xml, mtime=0) if compressed else xml


def text_of(data: bytes) -> str:
    return gzip.decompress(data).decode("utf-8") if data[:2] == b"\x1f\x8b" else data.decode("utf-8")


class ListContext(RunContext):
    def __init__(self, dry_run=False):
        self.dry_run = dry_run
        self.lines = []

    def log(self, message):
        self.lines.append(message)


class DowngradeTest(unittest.TestCase):
    def test_2027_to_2025_adds_missing_bounds(self):
        result = downgrade(project_bytes(46), 43)
        text = text_of(result.data)
        self.assertEqual(read_version(result.data), 43)
        self.assertEqual((result.fields_added, result.params_fixed), (5, 3))  # 2 + 1 + 2
        self.assertIn("<Name>Opacity</Name>\n\t\t<ParameterID>1</ParameterID>\n"
                      "\t\t<LowerBound>false</LowerBound>\n\t\t<UpperBound>true</UpperBound>\n"
                      "\t</VideoComponentParam>", text)
        # an existing UpperBound is kept, only LowerBound is added
        self.assertIn("<UpperBound>false</UpperBound>\n\t\t<LowerBound>false</LowerBound>", text)
        # complete parameters are untouched
        self.assertIn("<LowerBound>0</LowerBound>\n\t\t<UpperBound>4000</UpperBound>\n\t</Video", text)
        # Lumetri selector gets its special upper bound
        self.assertIn("<UpperBound>18446744073709551615</UpperBound>", text)

    def test_only_version_changes_between_new_releases(self):
        result = downgrade(project_bytes(46), 45)
        self.assertEqual(result.fields_added, 0)
        self.assertEqual(text_of(result.data), text_of(project_bytes(45)))

    def test_old_project_only_version_changes(self):
        result = downgrade(project_bytes(43), 42)
        self.assertEqual(result.fields_added, 0)
        self.assertEqual(text_of(result.data), text_of(project_bytes(42)))

    def test_refuses_same_or_newer_target(self):
        with self.assertRaises(ConversionError) as caught:
            downgrade(project_bytes(43), 43)
        self.assertEqual(caught.exception.args[0], "not_older")

    def test_refuses_non_project(self):
        with self.assertRaises(ConversionError):
            downgrade(gzip.compress(b"<html></html>"), 43)

    def test_plain_xml_stays_plain(self):
        result = downgrade(project_bytes(46, compressed=False), 43)
        self.assertTrue(result.data.startswith(b"<?xml"))


class ToolTest(unittest.TestCase):
    def setUp(self):
        i18n.add_strings(VersionConverter.TEXT)
        i18n.set_language("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name) / "Edit.prproj"
        self.project.write_bytes(project_bytes(46))
        self.original = self.project.read_bytes()

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, dry_run=False, target=43):
        values = {"project": str(self.project), "target": target, "output": ""}
        self.assertIsNone(VersionConverter().validate(values))
        ctx = ListContext(dry_run)
        VersionConverter().run(values, ctx)
        return ctx

    def test_saves_a_copy_and_never_overwrites(self):
        self.run_tool()
        self.run_tool()
        folder = Path(self.tmp.name)
        names = sorted(p.name for p in folder.iterdir())
        self.assertEqual(names, ["Edit (Premiere 2025) 2.prproj", "Edit (Premiere 2025).prproj", "Edit.prproj"])
        self.assertEqual(self.project.read_bytes(), self.original)
        self.assertEqual(read_version((folder / "Edit (Premiere 2025).prproj").read_bytes()), 43)

    def test_2027_to_2026(self):
        self.run_tool(target=45)
        converted = Path(self.tmp.name) / "Edit (Premiere 2026).prproj"
        self.assertEqual(read_version(converted.read_bytes()), 45)
        self.assertEqual(text_of(converted.read_bytes()), text_of(project_bytes(45)))

    def test_preview_saves_nothing(self):
        ctx = self.run_tool(dry_run=True)
        self.assertEqual([p.name for p in Path(self.tmp.name).iterdir()], ["Edit.prproj"])
        self.assertIn("Preview", ctx.lines[-1])

    def test_already_old_enough(self):
        self.project.write_bytes(project_bytes(42))
        ctx = self.run_tool(target=43)
        self.assertIn("already Premiere 2025 or older", ctx.lines[-1])
        self.assertEqual([p.name for p in Path(self.tmp.name).iterdir()], ["Edit.prproj"])


if __name__ == "__main__":
    unittest.main()
