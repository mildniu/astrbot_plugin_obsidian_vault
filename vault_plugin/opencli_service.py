from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field

from .url_utils import extract_first_url


@dataclass
class OpenCLICallRecord:
    site: str
    query: str
    count: int
    status: str


@dataclass
class OpenCLISearchResult:
    ok: bool
    answer: str
    records: list[OpenCLICallRecord] = field(default_factory=list)
    source: str | None = None


class OpenCLIService:
    AI_SITES = ("doubao", "gemini", "grok")

    def __init__(self, smart_search_text: str = ""):
        self.smart_search_text = smart_search_text

    def search(self, question: str, prefer_web: bool = False) -> OpenCLISearchResult:
        sites = self._list_sites()
        if not sites:
            return OpenCLISearchResult(ok=False, answer="当前环境没有可用的 opencli，无法执行联网搜索。")

        if prefer_web:
            web_result = self._search_web(question, sites)
            if web_result.ok:
                return web_result

        ai_result = self._search_ai(question, sites)
        if ai_result.ok:
            return ai_result

        if not prefer_web:
            web_result = self._search_web(question, sites)
            if web_result.ok:
                return web_result

        return OpenCLISearchResult(ok=False, answer="已尝试 opencli 搜索，但没有拿到可用结果。", records=ai_result.records)

    def format_result(self, result: OpenCLISearchResult) -> str:
        if not result.ok:
            return result.answer

        lines = [result.answer.strip(), "", "搜索摘要"]
        for item in result.records:
            lines.append(f"- 网站：{item.site} | 查询词：{item.query} | 次数：{item.count} | 状态：{item.status}")
        return "\n".join(lines)

    def browser_open(self, target: str) -> str:
        url = extract_first_url(target) or target.strip()
        if not url:
            return "请提供要浏览的网页链接。"

        output = self._run_command(["opencli", "browser", "open", url])
        state = self._run_command(["opencli", "browser", "state"])
        if not output and not state:
            return "浏览器自动化没有返回结果，请先确认 opencli browser 环境可用。"

        lines = ["浏览器已尝试打开目标页面。"]
        if state:
            lines.extend(["", state])
        return "\n".join(lines)

    def explore(self, target: str) -> str:
        url, site = self._split_url_and_extra(target)
        if not url:
            return "请提供要探索的网页链接。"

        cmd = ["opencli", "explore", url]
        if site:
            cmd.extend(["--site", site])
        output = self._run_command(cmd)
        if output:
            return output

        browser = self._run_command(["opencli", "browser", "open", url])
        state = self._run_command(["opencli", "browser", "state"])
        network = self._run_command(["opencli", "browser", "network"])
        if not browser and not state and not network:
            return "探索失败，请确认 opencli browser 环境和目标网址可访问。"

        parts = ["自动 explore 没有直接返回结果，下面是浏览器探索信息："]
        if state:
            parts.extend(["", "页面状态：", state])
        if network:
            parts.extend(["", "网络请求：", network])
        return "\n".join(parts)

    def oneshot_generate(self, target: str) -> str:
        url, goal = self._split_url_and_extra(target)
        if not url:
            return "请提供目标链接，格式例如：收录生成 https://example.com | 获取热榜"

        cmd = ["opencli", "generate", url]
        if goal:
            cmd.extend(["--goal", goal])
        output = self._run_command(cmd)
        if output:
            return output
        return "自动生成没有返回结果，请确认 opencli generate 在当前环境可用。"

    def autofix(self, target: str) -> str:
        site, command = self._split_words(target)
        if not site or not command:
            return "请提供要修复的 opencli 命令，格式例如：收录修复 xiaohongshu search"

        diagnostic = self._run_command(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"$env:OPENCLI_DIAGNOSTIC='1'; opencli {site} {command}",
            ]
        )
        if diagnostic:
            return diagnostic

        help_text = self._run_command(["opencli", site, command, "-h"])
        if help_text:
            return "\n".join(
                [
                    f"已尝试为 {site} {command} 读取诊断信息。",
                    "",
                    "当前命令帮助：",
                    help_text,
                ]
            )
        return "自动修复入口没有拿到结果，请确认站点名和命令名正确，并检查 opencli 环境。"

    def _search_ai(self, question: str, sites: set[str]) -> OpenCLISearchResult:
        site = self._choose_ai_site(question, sites)
        if not site:
            return OpenCLISearchResult(ok=False, answer="没有找到可用的 AI 搜索源。")

        commands = self._site_commands(site)
        command = self._pick_first(commands, ("ask", "search", "new"))
        if not command:
            return OpenCLISearchResult(ok=False, answer=f"{site} 当前没有可用的查询命令。")

        output = self._run_opencli(site, command, question)
        record = OpenCLICallRecord(site=site, query=question, count=1, status="success" if output else "failed")
        if not output:
            return OpenCLISearchResult(ok=False, answer=f"{site} 查询失败。", records=[record])

        return OpenCLISearchResult(ok=True, answer=output, records=[record], source=site)

    def _search_web(self, question: str, sites: set[str]) -> OpenCLISearchResult:
        url = extract_first_url(question)
        if url and "web" in sites:
            output = self._run_opencli("web", "read", url, use_url_flag=True)
            record = OpenCLICallRecord(site="web", query=url, count=1, status="success" if output else "failed")
            if output:
                return OpenCLISearchResult(ok=True, answer=output, records=[record], source="web")
            return OpenCLISearchResult(ok=False, answer="web 正文读取失败。", records=[record])

        for site in ("google", "wikipedia", "hackernews"):
            if site not in sites:
                continue
            commands = self._site_commands(site)
            command = self._pick_first(commands, ("search", "summary", "top"))
            if not command:
                continue
            output = self._run_opencli(site, command, question)
            record = OpenCLICallRecord(site=site, query=question, count=1, status="success" if output else "failed")
            if output:
                return OpenCLISearchResult(ok=True, answer=output, records=[record], source=site)
            return OpenCLISearchResult(ok=False, answer=f"{site} 查询失败。", records=[record])

        return OpenCLISearchResult(ok=False, answer="没有找到可用的专用搜索源。")

    def _choose_ai_site(self, question: str, sites: set[str]) -> str | None:
        has_chinese = bool(re.search(r"[\u4e00-\u9fff]", question))
        preferred = ["doubao", "gemini", "grok"] if has_chinese else ["gemini", "grok", "doubao"]
        for site in preferred:
            if site in sites:
                return site
        return None

    def _list_sites(self) -> set[str]:
        output = self._run_command(["opencli", "list", "-f", "json"])
        if not output:
            return set()

        try:
            data = json.loads(output)
        except Exception:
            return self._parse_site_names_from_text(output)

        sites: set[str] = set()
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    name = item.get("site") or item.get("name")
                    if name:
                        sites.add(str(name))
        elif isinstance(data, dict):
            for item in data.get("items", []):
                if isinstance(item, dict):
                    name = item.get("site") or item.get("name")
                    if name:
                        sites.add(str(name))
        return sites

    def _site_commands(self, site: str) -> list[str]:
        output = self._run_command(["opencli", site, "-h"])
        if not output:
            return []

        commands: list[str] = []
        for line in output.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("-"):
                continue
            if re.match(r"^[a-z0-9][a-z0-9-]*\s{2,}", stripped):
                commands.append(stripped.split()[0])
        return commands

    def _run_opencli(self, site: str, command: str, query: str, use_url_flag: bool = False) -> str | None:
        cmd = ["opencli", site, command]
        if use_url_flag:
            cmd.extend(["--url", query])
        else:
            cmd.append(query)
        cmd.extend(["-f", "md"])
        return self._run_command(cmd)

    def _run_command(self, cmd: list[str]) -> str | None:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=45,
                check=False,
            )
        except Exception:
            return None

        if proc.returncode != 0:
            return None

        output = (proc.stdout or "").strip()
        return output or None

    def _pick_first(self, commands: list[str], candidates: tuple[str, ...]) -> str | None:
        for item in candidates:
            if item in commands:
                return item
        return None

    def _parse_site_names_from_text(self, text: str) -> set[str]:
        sites: set[str] = set()
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", "-", "|")):
                continue
            token = stripped.split()[0]
            if re.match(r"^[a-z0-9][a-z0-9-]*$", token):
                sites.add(token)
        return sites

    def _split_url_and_extra(self, text: str) -> tuple[str | None, str | None]:
        parts = [part.strip() for part in text.split("|", 1)]
        url = extract_first_url(parts[0]) if parts else None
        extra = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
        return url, extra

    def _split_words(self, text: str) -> tuple[str | None, str | None]:
        parts = [item for item in text.strip().split() if item]
        if len(parts) < 2:
            return None, None
        return parts[0], parts[1]
