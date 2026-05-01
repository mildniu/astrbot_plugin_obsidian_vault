from __future__ import annotations

import mimetypes
import shutil
from dataclasses import dataclass
from os import path as ospath
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import urlretrieve
import shutil as py_shutil

from pypdf import PdfReader
from docx import Document
from openpyxl import load_workbook
from PIL import Image, ImageOps

from .text_utils import today_str

try:
    from astrbot.api import logger
except Exception:  # pragma: no cover - 本地脱离 AstrBot 自检
    import logging

    logger = logging.getLogger(__name__)


@dataclass
class AttachmentItem:
    kind: str
    name: str
    source: str
    saved_path: str | None = None
    url: str | None = None
    extracted_text: str | None = None


class AttachmentService:
    MEDIA_TYPES = {"image", "file", "record", "video"}

    def __init__(self, ocr_languages: str = "chi_sim+eng+jpn+kor", tesseract_cmd: str = ""):
        self.ocr_languages = ocr_languages
        self.tesseract_cmd = self._normalize_tesseract_cmd(tesseract_cmd.strip())

    def collect_from_event(self, event, vault_root: Path) -> list[AttachmentItem]:
        message_obj = getattr(event, "message_obj", None)
        items: list[AttachmentItem] = []
        seen_sources: set[tuple[str, str]] = set()
        if message_obj:
            chain = getattr(message_obj, "message", None) or []
            for component in chain:
                kind = component.__class__.__name__.lower()
                if kind not in self.MEDIA_TYPES:
                    continue
                source_key = self._component_source_key(kind=kind, component=component)
                if source_key in seen_sources:
                    continue
                item = self._materialize_component(kind=kind, component=component, vault_root=vault_root)
                if item:
                    seen_sources.add(source_key)
                    items.append(item)

        raw_parts = self._extract_raw_message_parts(event)
        for part in raw_parts:
            kind = str(part.get("type", "")).strip().lower()
            if kind not in self.MEDIA_TYPES:
                continue
            source_key = self._part_source_key(part=part)
            if source_key in seen_sources:
                continue
            item = self._materialize_part(part=part, vault_root=vault_root)
            if item:
                seen_sources.add(source_key)
                items.append(item)

        return self._dedupe_items(items)

    def render_for_ingest(self, items: list[AttachmentItem]) -> str:
        if not items:
            return ""

        lines = ["附件信息："]
        for item in items:
            detail = item.saved_path or item.url or item.source
            lines.append(f"- {item.kind}: {item.name} | {detail}")
            if item.extracted_text:
                lines.append("  提取内容：")
                lines.append(f"  {item.extracted_text}")
        return "\n".join(lines)

    def render_for_wiki(self, items: list[AttachmentItem], wiki_path: Path, vault_root: Path) -> str:
        if not items:
            return ""

        lines = ["## Attachments", ""]
        for item in items:
            if item.saved_path:
                target = vault_root / item.saved_path
                relative = ospath.relpath(target, wiki_path.parent).replace("\\", "/")
                lines.append(f"- [{item.name}]({relative})")
            elif item.url:
                lines.append(f"- {item.name}: {item.url}")
            else:
                lines.append(f"- {item.name}")
        return "\n".join(lines)

    def _materialize_component(self, kind: str, component, vault_root: Path) -> AttachmentItem | None:
        file_candidate = self._first_attr(component, ("file",))
        path_candidate = self._first_attr(component, ("path",))
        url_candidate = self._first_attr(component, ("url",))
        name_candidate = self._first_attr(component, ("name", "filename"))

        return self._materialize_source(
            kind=kind,
            vault_root=vault_root,
            file_candidate=file_candidate,
            path_candidate=path_candidate,
            url_candidate=url_candidate,
            name_candidate=name_candidate,
        )

    def _materialize_part(self, part: dict[str, Any], vault_root: Path) -> AttachmentItem | None:
        kind = str(part.get("type", "")).strip().lower()
        if kind not in self.MEDIA_TYPES:
            return None

        path_candidate = self._stringify(part.get("path"))
        url_candidate = self._stringify(part.get("url"))
        name_candidate = self._stringify(part.get("filename")) or self._stringify(part.get("name"))
        file_candidate = self._stringify(part.get("file"))

        return self._materialize_source(
            kind=kind,
            vault_root=vault_root,
            file_candidate=file_candidate,
            path_candidate=path_candidate,
            url_candidate=url_candidate,
            name_candidate=name_candidate,
        )

    def _component_source_key(self, kind: str, component) -> tuple[str, str]:
        file_candidate = self._first_attr(component, ("file",))
        path_candidate = self._first_attr(component, ("path",))
        url_candidate = self._first_attr(component, ("url",))
        source = path_candidate or file_candidate or url_candidate or ""
        return kind, source

    def _part_source_key(self, part: dict[str, Any]) -> tuple[str, str]:
        kind = str(part.get("type", "")).strip().lower()
        source = (
            self._stringify(part.get("path"))
            or self._stringify(part.get("file"))
            or self._stringify(part.get("url"))
            or ""
        )
        return kind, source

    def _materialize_source(
        self,
        *,
        kind: str,
        vault_root: Path,
        file_candidate: str | None,
        path_candidate: str | None,
        url_candidate: str | None,
        name_candidate: str | None,
    ) -> AttachmentItem | None:

        if not path_candidate and file_candidate and not self._looks_like_url(file_candidate):
            if file_candidate.startswith("file:///"):
                path_candidate = file_candidate[8:]
            else:
                path_candidate = file_candidate

        if not url_candidate and file_candidate and self._looks_like_url(file_candidate):
            url_candidate = file_candidate

        save_dir = vault_root / "assets" / "ingest" / today_str()
        save_dir.mkdir(parents=True, exist_ok=True)

        if path_candidate and Path(path_candidate).exists():
            src = Path(path_candidate)
            dst = self._next_path(save_dir, src.name)
            shutil.copy2(src, dst)
            extracted_text = self._extract_text(dst)
            logger.info(
                "vault attachment collected: kind=%s name=%s saved=%s extracted=%s",
                kind,
                src.name,
                dst,
                bool(extracted_text),
            )
            return AttachmentItem(
                kind=kind,
                name=src.name,
                source=str(src),
                saved_path=dst.relative_to(vault_root).as_posix(),
                extracted_text=extracted_text,
            )

        if url_candidate and str(url_candidate).startswith(("http://", "https://")):
            guessed_name = name_candidate or self._guess_name_from_url(str(url_candidate), kind)
            dst = self._next_path(save_dir, guessed_name)
            try:
                urlretrieve(str(url_candidate), dst)
                extracted_text = self._extract_text(dst)
                logger.info(
                    "vault attachment downloaded: kind=%s name=%s saved=%s extracted=%s",
                    kind,
                    dst.name,
                    dst,
                    bool(extracted_text),
                )
                return AttachmentItem(
                    kind=kind,
                    name=dst.name,
                    source=str(url_candidate),
                    saved_path=dst.relative_to(vault_root).as_posix(),
                    url=str(url_candidate),
                    extracted_text=extracted_text,
                )
            except Exception as exc:
                logger.warning("vault attachment download failed: kind=%s url=%s err=%s", kind, url_candidate, exc)
                return AttachmentItem(
                    kind=kind,
                    name=guessed_name,
                    source=str(url_candidate),
                    url=str(url_candidate),
                )

        if path_candidate or url_candidate or name_candidate:
            return AttachmentItem(
                kind=kind,
                name=str(name_candidate or f"{kind}-attachment"),
                source=str(path_candidate or url_candidate or file_candidate or ""),
                url=str(url_candidate) if url_candidate else None,
            )
        return None

    def _extract_raw_message_parts(self, event) -> list[dict[str, Any]]:
        message_obj = getattr(event, "message_obj", None)
        raw_message = getattr(message_obj, "raw_message", None) if message_obj else None
        payload = self._extract_raw_payload(raw_message)
        if not payload:
            return []

        candidates = []
        for key in ("message", "messages", "parts", "attachments"):
            value = payload.get(key)
            if isinstance(value, list):
                candidates.extend(self._normalize_raw_parts(value))

        content = payload.get("content")
        if isinstance(content, dict):
            for key in ("message", "messages", "parts", "attachments"):
                value = content.get(key)
                if isinstance(value, list):
                    candidates.extend(self._normalize_raw_parts(value))

        return candidates

    def _extract_raw_payload(self, raw_message) -> dict[str, Any] | None:
        if isinstance(raw_message, tuple) and len(raw_message) >= 3 and isinstance(raw_message[2], dict):
            return raw_message[2]
        if isinstance(raw_message, dict):
            return raw_message
        return None

    def _normalize_raw_parts(self, parts: list[Any]) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        for part in parts:
            if not isinstance(part, dict):
                continue
            kind = str(part.get("type", "")).strip().lower()
            if kind in self.MEDIA_TYPES:
                normalized.append(part)
        return normalized

    def _dedupe_items(self, items: list[AttachmentItem]) -> list[AttachmentItem]:
        deduped: list[AttachmentItem] = []
        seen: set[tuple[str, str, str, str]] = set()
        for item in items:
            key = (
                item.kind,
                item.name,
                item.saved_path or "",
                item.url or item.source,
            )
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped

    def _first_attr(self, component, names: tuple[str, ...]) -> str | None:
        for name in names:
            value = getattr(component, name, None)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    def _stringify(self, value: Any) -> str | None:
        if isinstance(value, str) and value.strip():
            return value.strip()
        return None

    def _guess_name_from_url(self, url: str, kind: str) -> str:
        parsed = urlparse(url)
        name = Path(parsed.path).name
        if name:
            return name
        ext = mimetypes.guess_extension(kind) or ""
        return f"{kind}-attachment{ext}"

    def _next_path(self, folder: Path, filename: str) -> Path:
        candidate = folder / filename
        if not candidate.exists():
            return candidate

        stem = candidate.stem
        suffix = candidate.suffix
        index = 2
        while True:
            retry = folder / f"{stem}-{index}{suffix}"
            if not retry.exists():
                return retry
            index += 1

    def debug_components(self, event) -> str:
        message_obj = getattr(event, "message_obj", None)
        if not message_obj:
            return "没有拿到 message_obj。"

        chain = getattr(message_obj, "message", None) or []
        lines = ["消息组件调试："]
        lines.append(f"- message_obj_type: {message_obj.__class__.__name__}")
        lines.append(f"- event_platform: {getattr(event, 'get_platform_name', lambda: '')()}")
        raw_message = getattr(message_obj, "raw_message", None)
        if raw_message is not None:
            lines.append(f"- raw_message_type: {raw_message.__class__.__name__}")
            lines.append(f"- raw_message_text: {str(raw_message)}")
            payload = self._extract_raw_payload(raw_message)
            if payload is not None:
                lines.append(f"- raw_payload_keys: {', '.join(sorted(payload.keys()))}")
                raw_parts = self._extract_raw_message_parts(event)
                lines.append(f"- raw_payload_media_parts: {len(raw_parts)}")
                for idx, part in enumerate(raw_parts, start=1):
                    summary = []
                    for key in ("type", "filename", "path", "url", "attachment_id"):
                        value = part.get(key)
                        if value:
                            summary.append(f"{key}={value}")
                    lines.append(f"  - raw_part#{idx}: " + (", ".join(summary) if summary else str(part)))

        if not chain:
            lines.append("- 消息链为空。")
            return "\n".join(lines)

        for idx, component in enumerate(chain, start=1):
            attrs = []
            for name in dir(component):
                if name.startswith("_"):
                    continue
                if name in {"model_computed_fields", "model_fields", "model_config"}:
                    continue
                try:
                    value = getattr(component, name, None)
                except Exception:
                    continue
                if callable(value):
                    continue
                if isinstance(value, (str, int, float, bool)) and str(value).strip():
                    attrs.append(f"{name}={value}")
            lines.append(f"- #{idx} {component.__class__.__name__}: " + (", ".join(attrs) if attrs else "no public scalar attrs"))
        return "\n".join(lines)

    def _extract_text(self, path: Path) -> str | None:
        suffix = path.suffix.lower()
        try:
            if suffix in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}:
                return self._extract_image_ocr(path)
            if suffix == ".pdf":
                return self._extract_pdf(path)
            if suffix == ".docx":
                return self._extract_docx(path)
            if suffix in {".xlsx", ".xlsm", ".xltx", ".xltm"}:
                return self._extract_xlsx(path)
            if suffix in {".txt", ".md", ".csv"}:
                return self._extract_plain(path)
        except Exception as exc:
            logger.warning("vault attachment text extract failed: path=%s err=%s", path, exc)
            return None
        return None

    def _extract_pdf(self, path: Path) -> str | None:
        reader = PdfReader(str(path))
        texts: list[str] = []
        for page in reader.pages[:10]:
            text = page.extract_text() or ""
            if text.strip():
                texts.append(text.strip())
        return self._truncate("\n".join(texts))

    def _extract_docx(self, path: Path) -> str | None:
        doc = Document(str(path))
        texts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        return self._truncate("\n".join(texts))

    def _extract_xlsx(self, path: Path) -> str | None:
        wb = load_workbook(filename=str(path), read_only=True, data_only=True)
        try:
            parts: list[str] = []
            for sheet in wb.worksheets[:3]:
                parts.append(f"[Sheet] {sheet.title}")
                row_count = 0
                for row in sheet.iter_rows(values_only=True):
                    values = [str(v).strip() for v in row if v is not None and str(v).strip()]
                    if not values:
                        continue
                    parts.append(" | ".join(values))
                    row_count += 1
                    if row_count >= 20:
                        break
            return self._truncate("\n".join(parts))
        finally:
            wb.close()

    def _extract_plain(self, path: Path) -> str | None:
        return self._truncate(path.read_text(encoding="utf-8", errors="ignore"))

    def _extract_image_ocr(self, path: Path) -> str | None:
        tesseract_path = self.tesseract_cmd or self._normalize_tesseract_cmd(py_shutil.which("tesseract") or "") or ""
        if not tesseract_path:
            logger.info("vault OCR skipped: tesseract not found for %s", path)
            return None

        try:
            import pytesseract
        except Exception:
            logger.info("vault OCR skipped: pytesseract not installed for %s", path)
            return None

        if self.tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = self.tesseract_cmd
        else:
            pytesseract.pytesseract.tesseract_cmd = tesseract_path

        image = Image.open(path)
        try:
            prepared = self._prepare_image_for_ocr(image)
            logger.info(
                "vault OCR start: path=%s lang=%s tesseract=%s size=%sx%s",
                path,
                self.ocr_languages,
                tesseract_path,
                prepared.size[0],
                prepared.size[1],
            )
            text = pytesseract.image_to_string(prepared, lang=self.ocr_languages)
            if not text.strip():
                logger.info("vault OCR primary empty, fallback to eng: %s", path)
                text = pytesseract.image_to_string(prepared, lang="eng")
            truncated = self._truncate(text)
            logger.info("vault OCR done: path=%s extracted=%s chars=%s", path, bool(truncated), len(truncated or ""))
            return truncated
        except Exception as exc:
            logger.warning("vault OCR failed: path=%s err=%s", path, exc)
            return None
        finally:
            image.close()

    def _prepare_image_for_ocr(self, image: Image.Image) -> Image.Image:
        grayscale = ImageOps.grayscale(image)
        autocontrast = ImageOps.autocontrast(grayscale)
        width, height = autocontrast.size
        if width < 1600:
            scale = max(2, int(1600 / max(width, 1)))
            autocontrast = autocontrast.resize((width * scale, height * scale))
        return autocontrast

    def _truncate(self, text: str, limit: int = 4000) -> str | None:
        compact = text.strip()
        if not compact:
            return None
        if len(compact) <= limit:
            return compact
        return compact[:limit].rstrip() + "\n...[truncated]"

    def _looks_like_url(self, text: str) -> bool:
        return text.startswith(("http://", "https://", "file:///"))

    def _normalize_tesseract_cmd(self, value: str) -> str:
        if not value:
            return ""

        candidate = Path(value)
        text = str(candidate)
        lower_text = text.lower().rstrip("\\/")

        if lower_text.endswith("tesseract.exe"):
            return text

        if lower_text.endswith("tesseract"):
            return text + ".exe"

        if lower_text.endswith("tesseract-ocr") or lower_text.endswith("tesseract-ocr".lower()):
            return str(candidate / "tesseract.exe")

        if candidate.is_dir():
            exe_path = candidate / "tesseract.exe"
            if exe_path.exists():
                return str(exe_path)

        if candidate.suffix.lower() != ".exe":
            exe_candidate = candidate.parent / f"{candidate.name}.exe"
            if exe_candidate.exists():
                return str(exe_candidate)

        return str(candidate)
