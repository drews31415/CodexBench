"""DL-044 B1: Windows reports execute bits for .bat/.cmd/.exe by extension on path stats only."""

from aah.workspace.snapshot import read_regular


def test_extension_executables_read_as_regular_files(tmp_path):
    for name in ("make.bat", "run.cmd", "notes.txt"):
        path = tmp_path / name
        path.write_bytes(b"echo x\r\n")
        assert read_regular(path) == (b"echo x\r\n", "100644")
