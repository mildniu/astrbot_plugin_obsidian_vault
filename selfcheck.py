from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parent
REQUIRED_FILES = [
    "metadata.yaml",
    "README.md",
    "_conf_schema.json",
    "main.py",
    "__init__.py",
    "vault_plugin/runtime.py",
]


def check_exists() -> list[dict]:
    results = []
    for rel in REQUIRED_FILES:
        path = PLUGIN_ROOT / rel
        results.append(
            {
                "name": rel,
                "ok": path.exists(),
                "detail": "exists" if path.exists() else "missing",
            }
        )
    return results


def check_imports() -> list[dict]:
    modules = [
        "astrbot",
        "astrbot.api",
        "astrbot.api.star",
        "astrbot.api.event",
    ]
    results = []
    for name in modules:
        try:
            spec = importlib.util.find_spec(name)
            ok = spec is not None
            detail = "ok" if ok else "missing"
        except ModuleNotFoundError:
            ok = False
            detail = "missing"
        results.append({"name": name, "ok": ok, "detail": detail})
    return results


def check_commands() -> list[dict]:
    commands = ["opencli", "defuddle", "tesseract"]
    results = []
    for name in commands:
        path = shutil.which(name)
        results.append(
            {
                "name": name,
                "ok": bool(path),
                "detail": path or "not found",
            }
        )
    return results


def check_tesseract_config() -> dict:
    schema_path = PLUGIN_ROOT / "_conf_schema.json"
    if not schema_path.exists():
        return {"ok": False, "detail": "_conf_schema.json missing"}

    try:
        data = json.loads(schema_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "detail": f"schema parse failed: {exc}"}

    config_item = data.get("tesseract_cmd")
    if not isinstance(config_item, dict):
        return {"ok": False, "detail": "tesseract_cmd not declared"}

    default_value = str(config_item.get("default", "")).strip()
    if not default_value:
        return {"ok": True, "detail": "schema supports tesseract_cmd; default empty"}

    normalized = default_value
    if os.path.isdir(default_value):
        normalized = str(Path(default_value) / "tesseract.exe")
    elif not default_value.lower().endswith(".exe") and os.path.exists(default_value + ".exe"):
        normalized = default_value + ".exe"

    exists = os.path.exists(normalized)
    kind = "dir" if os.path.isdir(default_value) else "file"
    return {
        "ok": exists,
        "detail": f"default={default_value} ({kind}) -> normalized={normalized} | {'exists' if exists else 'missing'}",
    }


def check_metadata() -> dict:
    path = PLUGIN_ROOT / "metadata.yaml"
    if not path.exists():
        return {"ok": False, "detail": "metadata.yaml missing"}

    text = path.read_text(encoding="utf-8")
    required_keys = ["name:", "version:", "author:", "desc:"]
    missing = [key.rstrip(":") for key in required_keys if key not in text]
    if missing:
        return {"ok": False, "detail": f"missing keys: {', '.join(missing)}"}
    return {"ok": True, "detail": "basic keys present"}


def check_python_compile() -> dict:
    files = sorted(PLUGIN_ROOT.rglob("*.py"))
    try:
        import py_compile

        for path in files:
            py_compile.compile(str(path), doraise=True)
    except Exception as exc:
        return {"ok": False, "detail": str(exc)}
    return {"ok": True, "detail": f"compiled {len(files)} python files"}


def check_opencli_list() -> dict:
    if not shutil.which("opencli"):
        return {"ok": False, "detail": "opencli not found"}

    try:
        proc = subprocess.run(
            ["opencli", "list", "-f", "json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=30,
            check=False,
        )
    except Exception as exc:
        return {"ok": False, "detail": str(exc)}

    if proc.returncode != 0:
        return {"ok": False, "detail": (proc.stderr or proc.stdout or "").strip() or "opencli list failed"}

    try:
        json.loads(proc.stdout or "[]")
    except Exception:
        return {"ok": False, "detail": "opencli list returned non-json output"}
    return {"ok": True, "detail": "opencli list ok"}


def render_report() -> str:
    sections = {
        "files": check_exists(),
        "imports": check_imports(),
        "commands": check_commands(),
    }
    metadata = check_metadata()
    py_compile_result = check_python_compile()
    opencli_result = check_opencli_list()
    tesseract_config = check_tesseract_config()
    try:
        import pytesseract  # noqa: F401
        ocr_python = {"ok": True, "detail": "pytesseract installed"}
    except Exception:
        ocr_python = {"ok": False, "detail": "pytesseract missing"}

    lines = ["插件自检", ""]

    lines.append(f"metadata: {'OK' if metadata['ok'] else 'FAIL'} | {metadata['detail']}")
    lines.append(f"python: {'OK' if py_compile_result['ok'] else 'FAIL'} | {py_compile_result['detail']}")
    lines.append(f"opencli-list: {'OK' if opencli_result['ok'] else 'FAIL'} | {opencli_result['detail']}")
    lines.append(f"ocr-python: {'OK' if ocr_python['ok'] else 'FAIL'} | {ocr_python['detail']}")
    lines.append(f"tesseract-config: {'OK' if tesseract_config['ok'] else 'FAIL'} | {tesseract_config['detail']}")
    lines.append("")

    for section, items in sections.items():
        lines.append(section)
        for item in items:
            status = "OK" if item["ok"] else "FAIL"
            lines.append(f"- {item['name']}: {status} | {item['detail']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


if __name__ == "__main__":
    print(render_report())
