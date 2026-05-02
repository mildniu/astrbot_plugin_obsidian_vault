from __future__ import annotations

from os import path as ospath
from pathlib import Path
import subprocess
import shutil

from astrbot.core.utils.astrbot_path import get_astrbot_data_path

from .attachment_service import AttachmentService
from .default_templates import DEFAULT_AI_CONFIG, DEFAULT_INDEX, DEFAULT_LOG, DEFAULT_USAGE
from .ingest_service import IngestService
from .lint_service import LintService
from .models import IngestCommandResult, QueryCommandResult, ToolStatus, VaultReport, VaultStatus
from .opencli_service import OpenCLIService
from .query_service import QueryService
from .skill_loader import SkillLoader
from .url_utils import extract_first_url


class PluginRuntime:
    AI_CONFIG_PATH = ".astrbot/AI_CONFIG.md"
    REQUIRED_DIRS = ("raw", "wiki", "assets", ".astrbot")
    REQUIRED_FILES = {
        AI_CONFIG_PATH: DEFAULT_AI_CONFIG,
        "wiki/index.md": DEFAULT_INDEX,
        "wiki/log.md": DEFAULT_LOG,
        "wiki/使用指南.md": DEFAULT_USAGE,
    }

    def __init__(self, plugin_name: str, config):
        self.plugin_name = plugin_name
        self.config = config
        self.plugin_root = Path(__file__).resolve().parent.parent
        self.auto_init_on_load = bool(config.get("auto_init_on_load", True))
        self.allow_command_override_path = bool(config.get("allow_command_override_path", True))
        self.merge_same_title_notes = bool(config.get("merge_same_title_notes", True))
        self.ocr_languages = str(config.get("ocr_languages", "chi_sim+eng+jpn+kor")).strip() or "chi_sim+eng+jpn+kor"
        self.tesseract_cmd = str(config.get("tesseract_cmd", "")).strip()
        self.ingest_service = IngestService()
        self.attachment_service = AttachmentService(
            ocr_languages=self.ocr_languages,
            tesseract_cmd=self.tesseract_cmd,
        )
        self.query_service = QueryService()
        self.lint_service = LintService()
        self.skill_loader = SkillLoader(plugin_root=self.plugin_root)
        self.opencli_service = OpenCLIService(smart_search_text=self.skill_loader.load_skill_text("smart-search"))

    def resolve_vault_root(self, override_path: str | None = None) -> Path:
        raw_path = (override_path or self.config.get("vault_path", "") or "").strip()
        if raw_path:
            return Path(raw_path).expanduser().resolve()

        base = Path(get_astrbot_data_path()) / "plugin_data" / self.plugin_name / "vault"
        return base.resolve()

    def ensure_vault(self, override_path: str | None = None) -> VaultReport:
        vault_root = self.resolve_vault_root(override_path=override_path)
        report = VaultReport(vault_root=vault_root)

        vault_root.mkdir(parents=True, exist_ok=True)
        for dir_name in self.REQUIRED_DIRS:
            path = vault_root / dir_name
            if path.exists():
                report.existing_dirs.append(dir_name)
            else:
                path.mkdir(parents=True, exist_ok=True)
                report.created_dirs.append(dir_name)

        for relative_path, content in self.REQUIRED_FILES.items():
            path = vault_root / relative_path
            if path.exists():
                report.existing_files.append(relative_path)
                continue

            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            report.created_files.append(relative_path)

        self._migrate_legacy_ai_config(vault_root=vault_root, report=report)

        return report

    def inspect_vault(self) -> VaultStatus:
        vault_root = self.resolve_vault_root()
        status = VaultStatus(vault_root=vault_root, exists=vault_root.exists())

        for dir_name in self.REQUIRED_DIRS:
            if not (vault_root / dir_name).exists():
                status.missing_dirs.append(dir_name)

        for relative_path in self.REQUIRED_FILES:
            if not (vault_root / relative_path).exists():
                status.missing_files.append(relative_path)

        return status

    def render_init_report(self, report: VaultReport) -> str:
        lines = [f"知识库目录已就绪：{report.vault_root}"]

        if report.created_dirs:
            lines.append("新建目录：" + "、".join(report.created_dirs))
        if report.created_files:
            lines.append("新建文件：" + "、".join(report.created_files))
        if not report.created_dirs and not report.created_files:
            lines.append("目录和基础文件都已经存在，没有重复创建。")

        return "\n".join(lines)

    def render_status_report(self, status: VaultStatus) -> str:
        lines = [f"当前知识库目录：{status.vault_root}"]

        if not status.exists:
            lines.append("目录还不存在，可以先执行 /vault_init")
            return "\n".join(lines)

        if not status.missing_dirs and not status.missing_files:
            lines.append("基础目录和文件完整。")
            return "\n".join(lines)

        if status.missing_dirs:
            lines.append("缺少目录：" + "、".join(status.missing_dirs))
        if status.missing_files:
            lines.append("缺少文件：" + "、".join(status.missing_files))

        return "\n".join(lines)

    def ingest_from_command(self, raw_input: str, attachment_markdown: str = "") -> IngestCommandResult:
        try:
            report = self.ensure_vault()
            parsed = self.ingest_service.parse_command_text(raw_input=raw_input)
            generated = self.ingest_service.build_fallback_generation(parsed)
            result = self.ingest_service.ingest(
                vault_root=report.vault_root,
                parsed=parsed,
                generated=generated,
                merge_same_title_notes=self.merge_same_title_notes,
                attachment_markdown=attachment_markdown,
            )
            return IngestCommandResult(
                ok=True,
                message="收录完成",
                vault_root=result.vault_root,
                raw_path=result.raw_path,
                wiki_path=result.wiki_path,
                title=result.title,
                action=result.action,
            )
        except Exception as exc:
            return IngestCommandResult(ok=False, message=str(exc))

    def ingest_with_generated(self, raw_input: str, generated, attachment_markdown: str = "") -> IngestCommandResult:
        try:
            report = self.ensure_vault()
            parsed = self.ingest_service.parse_command_text(raw_input=raw_input)
            result = self.ingest_service.ingest(
                vault_root=report.vault_root,
                parsed=parsed,
                generated=generated,
                merge_same_title_notes=self.merge_same_title_notes,
                attachment_markdown=attachment_markdown,
            )
            return IngestCommandResult(
                ok=True,
                message="收录完成",
                vault_root=result.vault_root,
                raw_path=result.raw_path,
                wiki_path=result.wiki_path,
                title=result.title,
                action=result.action,
            )
        except Exception as exc:
            return IngestCommandResult(ok=False, message=str(exc))

    def render_ingest_report(self, result: IngestCommandResult) -> str:
        if not result.ok:
            return f"收录失败：{result.message}"

        assert result.vault_root is not None
        assert result.raw_path is not None
        assert result.wiki_path is not None
        assert result.title is not None

        raw_rel = ospath.relpath(result.raw_path, result.vault_root).replace("\\", "/")
        wiki_rel = ospath.relpath(result.wiki_path, result.vault_root).replace("\\", "/")
        return "\n".join(
            [
                f"收录完成：{result.title}",
                f"raw：{raw_rel}",
                f"wiki：{wiki_rel}",
                f"动作：{result.action or 'created'}",
                "index 和 log 已更新。",
            ]
        )

    def build_query_context(self, raw_input: str):
        report = self.ensure_vault()
        parsed = self.query_service.parse_command_text(raw_input=raw_input)
        return self.query_service.build_context(vault_root=report.vault_root, parsed=parsed)

    def build_fallback_query_result(self, raw_input: str) -> QueryCommandResult:
        try:
            context = self.build_query_context(raw_input=raw_input)
            answer = self.query_service.build_fallback_answer(context)
            matched_paths = [entry.relative_path for entry in context.entries]
            return QueryCommandResult(ok=True, message="查询完成", answer=answer, matched_paths=matched_paths)
        except Exception as exc:
            return QueryCommandResult(ok=False, message=str(exc))

    def archive_query_answer(self, raw_input: str, answer: str) -> QueryCommandResult:
        try:
            report = self.ensure_vault()
            parsed = self.query_service.parse_command_text(raw_input=raw_input)
            archived = self.query_service.archive_answer(vault_root=report.vault_root, question=parsed.question, answer=answer)
            relative_path = ospath.relpath(archived.wiki_path, report.vault_root).replace("\\", "/")
            return QueryCommandResult(
                ok=True,
                message="归档完成",
                answer=answer,
                archived_path=relative_path,
            )
        except Exception as exc:
            return QueryCommandResult(ok=False, message=str(exc))

    def lint_vault(self) -> str:
        report = self.ensure_vault()
        result = self.lint_service.run(vault_root=report.vault_root)
        return self.lint_service.render_report(result)

    def get_ingest_skill_context(self) -> str:
        chunks: list[str] = []
        for name in ("obsidian-markdown", "defuddle"):
            text = self.skill_loader.load_skill_text(name)
            if text:
                chunks.append(f"[{name}]\n{text}")
        return "\n\n".join(chunks)

    def preprocess_ingest_body(self, raw_body: str) -> str:
        url = extract_first_url(raw_body)
        if not url:
            return raw_body

        extracted = self._run_defuddle(url)
        if not extracted:
            return raw_body

        return f"原始链接：{url}\n\n网页正文：\n{extracted}"

    def get_skill_status_report(self) -> str:
        skills = self.skill_loader.list_skills()
        if not skills:
            return "当前插件里没有内置 skill。"

        lines = ["当前插件内置的 skill："]
        lines.extend(f"- {name}" for name in skills)
        lines.extend(
            [
                "",
                "当前已接入主流程：",
                "- obsidian-markdown：用于收录整理输出",
                "- defuddle：用于网页链接正文提取",
                "- smart-search：本地未命中时用于联网搜索路由",
                "- opencli-usage：作为联网搜索命令能力",
                "- opencli-browser：用于收录浏览",
                "- opencli-explorer：用于收录探索",
                "- opencli-oneshot：用于收录生成",
                "- opencli-autofix：用于收录修复",
            ]
        )
        return "\n".join(lines)

    def doctor_report(self) -> str:
        tools = self.inspect_tooling()
        lines = ["环境检查"]
        lines.append(f"- ocr-languages：{self.ocr_languages}")
        lines.append(f"- tesseract-cmd：{self.tesseract_cmd or '(auto detect)'}")
        for tool in tools:
            status = "可用" if tool.available else "不可用"
            lines.append(f"- {tool.name}：{status} | {tool.detail}")

        if any(not item.available for item in tools):
            lines.extend(
                [
                    "",
                    "提示：",
                    "- `opencli` 不可用时，联网搜索、浏览、探索、生成、修复都无法运行",
                    "- `defuddle` 不可用时，网页收藏会跳过正文提取，直接按原链接内容处理",
                ]
            )
        return "\n".join(lines)

    def inspect_tooling(self) -> list[ToolStatus]:
        items: list[ToolStatus] = []

        opencli_path = shutil.which("opencli")
        if opencli_path:
            version = self._run_version(["opencli", "--version"])
            items.append(ToolStatus(name="opencli", available=True, detail=f"{opencli_path} {version}".strip()))
        else:
            items.append(ToolStatus(name="opencli", available=False, detail="未找到命令"))

        defuddle_path = shutil.which("defuddle")
        if defuddle_path:
            version = self._run_version(["defuddle", "--version"])
            items.append(ToolStatus(name="defuddle", available=True, detail=f"{defuddle_path} {version}".strip()))
        else:
            items.append(ToolStatus(name="defuddle", available=False, detail="未找到命令"))

        tesseract_path = shutil.which("tesseract")
        if tesseract_path:
            version = self._run_version(["tesseract", "--version"]).splitlines()[0]
            items.append(ToolStatus(name="tesseract", available=True, detail=f"{tesseract_path} {version}".strip()))
        else:
            items.append(ToolStatus(name="tesseract", available=False, detail="未找到命令"))

        return items

    def collect_attachments(self, event) -> tuple[str, str]:
        report = self.ensure_vault()
        items = self.attachment_service.collect_from_event(event=event, vault_root=report.vault_root)
        ingest_note = self.attachment_service.render_for_ingest(items)
        wiki_note = self.attachment_service.render_for_wiki(
            items=items,
            wiki_path=report.vault_root / "wiki" / "tmp.md",
            vault_root=report.vault_root,
        )
        return ingest_note, wiki_note

    def debug_message_components(self, event) -> str:
        return self.attachment_service.debug_components(event)

    def _migrate_legacy_ai_config(self, vault_root: Path, report: VaultReport) -> None:
        target_path = vault_root / self.AI_CONFIG_PATH
        if target_path.exists():
            return

        legacy_candidates = [
            vault_root / "AI_CONFIG.md",
            vault_root / ".astrbot" / "obsidian_config" / "AI_CONFIG.md",
        ]
        source_path = next((path for path in legacy_candidates if path.exists() and path != target_path), None)
        if not source_path:
            return

        target_path.parent.mkdir(parents=True, exist_ok=True)
        source_path.replace(target_path)
        report.created_files = [item for item in report.created_files if item != self.AI_CONFIG_PATH]
        report.created_files.append(self.AI_CONFIG_PATH)

    def _run_defuddle(self, url: str) -> str | None:
        try:
            proc = subprocess.run(
                ["defuddle", "parse", url, "--md"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=30,
                check=False,
            )
        except Exception:
            return None

        if proc.returncode != 0:
            return None

        output = (proc.stdout or "").strip()
        return output or None

    def _run_version(self, cmd: list[str]) -> str:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=10,
                check=False,
            )
        except Exception:
            return ""

        return ((proc.stdout or "") or (proc.stderr or "")).strip()

    def web_search(self, question: str, prefer_web: bool = False) -> str:
        result = self.opencli_service.search(question=question, prefer_web=prefer_web)
        return self.opencli_service.format_result(result)

    def browser_open(self, target: str) -> str:
        return self.opencli_service.browser_open(target)

    def explore_site(self, target: str) -> str:
        return self.opencli_service.explore(target)

    def oneshot_generate(self, target: str) -> str:
        return self.opencli_service.oneshot_generate(target)

    def autofix_opencli(self, target: str) -> str:
        return self.opencli_service.autofix(target)
