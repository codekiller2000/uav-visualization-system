from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_vendor_scripts_exist():
    scripts = ROOT / "vendor" / "scripts"
    for name in ("vault_cli.py", "snapshot_reader.py", "snapshot_workflows.py", "windows_live.py"):
        assert (scripts / name).is_file(), f"缺少上游脚本 {name}"


def test_app_dirs_exist():
    assert (ROOT / "app").is_dir()
    assert (ROOT / "app" / "static").is_dir()
