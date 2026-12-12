"""The version of Cutlery.

"dev" when running from the source code. The GitHub Action that builds a
release writes the release's tag here (e.g. "0.1.0-alpha.2") before building,
so every downloaded app knows its version and can look for newer ones.
"""
VERSION = "dev"
