from __future__ import annotations

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

from .vault_plugin.runtime import PluginRuntime


class ObsidianVaultPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        self.runtime = PluginRuntime(plugin_name=self.name or "astrbot_plugin_obsidian_vault", config=config)

        if self.runtime.auto_init_on_load:
            try:
                report = self.runtime.ensure_vault()
                logger.info("vault initialized on load: %s", report.vault_root)
            except Exception as exc:  # pragma: no cover - 运行期兜底
                logger.error("failed to initialize vault on load: %s", exc)

    @filter.command("vault_init")
    async def vault_init(self, event: AstrMessageEvent):
        """初始化或修复本地知识库目录"""
        override_path = ""
        if self.runtime.allow_command_override_path:
            override_path = (event.message_str or "").strip()

        report = self.runtime.ensure_vault(override_path=override_path or None)
        yield event.plain_result(self.runtime.render_init_report(report))

    @filter.command("vault_status")
    async def vault_status(self, event: AstrMessageEvent):
        """查看知识库目录状态"""
        report = self.runtime.inspect_vault()
        yield event.plain_result(self.runtime.render_status_report(report))

    @filter.command("vault_skills")
    async def vault_skills(self, event: AstrMessageEvent):
        """查看插件内置 skill 状态"""
        yield event.plain_result(self.runtime.get_skill_status_report())

    @filter.command("vault_doctor")
    async def vault_doctor(self, event: AstrMessageEvent):
        """检查 opencli 和 defuddle 环境"""
        yield event.plain_result(self.runtime.doctor_report())

    @filter.command("vault_debug_message")
    async def vault_debug_message(self, event: AstrMessageEvent):
        """调试当前消息里的附件组件"""
        yield event.plain_result(self.runtime.debug_message_components(event))

    @filter.command("wiki_ingest", alias={"vault_ingest"})
    async def wiki_ingest(self, event: AstrMessageEvent):
        """收录文本到本地知识库"""
        raw_input = event.message_str or ""
        result = await self._run_ingest(raw_input=raw_input, event=event)
        yield event.plain_result(self.runtime.render_ingest_report(result))

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def ingest_by_prefix(self, event: AstrMessageEvent):
        """以“收录”开头的自然消息触发收录"""
        raw_input = (event.message_str or "").strip()
        if raw_input.startswith(("收录查询", "收录搜索", "收录浏览", "收录探索", "收录生成", "收录修复")):
            return
        if not raw_input.startswith("收录"):
            return

        result = await self._run_ingest(raw_input=raw_input, event=event)
        event.stop_event()
        yield event.plain_result(self.runtime.render_ingest_report(result))

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def query_by_prefix(self, event: AstrMessageEvent):
        """以“收录查询”开头的自然消息触发查询"""
        raw_input = (event.message_str or "").strip()
        if not raw_input.startswith("收录查询"):
            return

        try:
            context = self.runtime.build_query_context(raw_input=raw_input)
        except Exception as exc:
            event.stop_event()
            yield event.plain_result(f"查询失败：{exc}")
            return

        if not context.entries:
            answer = self.runtime.web_search(raw_input)
            event.stop_event()
            yield event.plain_result(answer)
            return

        provider = self.context.get_using_provider(umo=event.unified_msg_origin)
        if not provider:
            fallback = self.runtime.build_fallback_query_result(raw_input=raw_input)
            event.stop_event()
            yield event.plain_result(fallback.answer or fallback.message)
            return

        system_prompt, prompt = self.runtime.query_service.build_llm_prompt(context)
        llm_resp = await provider.text_chat(prompt=prompt, context=[], system_prompt=system_prompt)
        answer = getattr(llm_resp, "completion_text", "") or ""
        if not answer and getattr(llm_resp, "result_chain", None):
            answer = str(llm_resp.result_chain)
        if not answer:
            answer = self.runtime.query_service.build_fallback_answer(context)

        event.stop_event()
        yield event.plain_result(answer)

    @filter.command("wiki_query")
    async def wiki_query(self, event: AstrMessageEvent):
        """根据当前 wiki 回答问题"""
        raw_input = event.message_str or ""
        try:
            context = self.runtime.build_query_context(raw_input=raw_input)
        except Exception as exc:
            yield event.plain_result(f"查询失败：{exc}")
            return

        if not context.entries:
            yield event.plain_result(self.runtime.web_search(raw_input))
            return

        provider = self.context.get_using_provider(umo=event.unified_msg_origin)
        if not provider:
            fallback = self.runtime.build_fallback_query_result(raw_input=raw_input)
            yield event.plain_result(fallback.answer or fallback.message)
            return

        system_prompt, prompt = self.runtime.query_service.build_llm_prompt(context)
        llm_resp = await provider.text_chat(prompt=prompt, context=[], system_prompt=system_prompt)
        answer = getattr(llm_resp, "completion_text", "") or ""
        if not answer and getattr(llm_resp, "result_chain", None):
            answer = str(llm_resp.result_chain)
        if not answer:
            answer = self.runtime.query_service.build_fallback_answer(context)

        yield event.plain_result(answer)

    @filter.command("wiki_query_archive")
    async def wiki_query_archive(self, event: AstrMessageEvent):
        """查询并归档回答到 wiki"""
        raw_input = event.message_str or ""
        try:
            context = self.runtime.build_query_context(raw_input=raw_input)
        except Exception as exc:
            yield event.plain_result(f"归档失败：{exc}")
            return

        provider = self.context.get_using_provider(umo=event.unified_msg_origin)
        if provider:
            system_prompt, prompt = self.runtime.query_service.build_llm_prompt(context)
            llm_resp = await provider.text_chat(prompt=prompt, context=[], system_prompt=system_prompt)
            answer = getattr(llm_resp, "completion_text", "") or ""
            if not answer and getattr(llm_resp, "result_chain", None):
                answer = str(llm_resp.result_chain)
        else:
            answer = self.runtime.query_service.build_fallback_answer(context)

        if not answer:
            answer = self.runtime.query_service.build_fallback_answer(context)

        archived = self.runtime.archive_query_answer(raw_input=raw_input, answer=answer)
        if not archived.ok:
            yield event.plain_result(f"归档失败：{archived.message}")
            return

        lines = [answer]
        if archived.archived_path:
            lines.extend(["", f"已归档到：{archived.archived_path}"])
        yield event.plain_result("\n".join(lines))

    @filter.command("wiki_lint", alias={"vault_lint"})
    async def wiki_lint(self, event: AstrMessageEvent):
        """检查并修复基础索引问题和坏链"""
        report = self.runtime.lint_vault()
        yield event.plain_result(report)

    @filter.command("wiki_search")
    async def wiki_search(self, event: AstrMessageEvent):
        """直接使用 opencli 联网搜索"""
        raw_input = event.message_str or ""
        yield event.plain_result(self.runtime.web_search(raw_input, prefer_web=True))

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def search_by_prefix(self, event: AstrMessageEvent):
        """以“收录搜索”开头的自然消息触发联网搜索"""
        raw_input = (event.message_str or "").strip()
        if not raw_input.startswith("收录搜索"):
            return

        answer = self.runtime.web_search(raw_input, prefer_web=True)
        event.stop_event()
        yield event.plain_result(answer)

    @filter.command("wiki_browser")
    async def wiki_browser(self, event: AstrMessageEvent):
        """直接调用 opencli browser 打开网页"""
        yield event.plain_result(self.runtime.browser_open(event.message_str or ""))

    @filter.command("wiki_explore")
    async def wiki_explore(self, event: AstrMessageEvent):
        """直接调用 opencli explore 探索站点"""
        yield event.plain_result(self.runtime.explore_site(event.message_str or ""))

    @filter.command("wiki_generate")
    async def wiki_generate(self, event: AstrMessageEvent):
        """直接调用 opencli generate 生成适配器"""
        yield event.plain_result(self.runtime.oneshot_generate(event.message_str or ""))

    @filter.command("wiki_autofix")
    async def wiki_autofix(self, event: AstrMessageEvent):
        """直接调用 opencli 自动诊断入口"""
        yield event.plain_result(self.runtime.autofix_opencli(event.message_str or ""))

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def browser_by_prefix(self, event: AstrMessageEvent):
        raw_input = (event.message_str or "").strip()
        if not raw_input.startswith("收录浏览"):
            return
        event.stop_event()
        yield event.plain_result(self.runtime.browser_open(raw_input[len("收录浏览"):].strip()))

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def explore_by_prefix(self, event: AstrMessageEvent):
        raw_input = (event.message_str or "").strip()
        if not raw_input.startswith("收录探索"):
            return
        event.stop_event()
        yield event.plain_result(self.runtime.explore_site(raw_input[len("收录探索"):].strip()))

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def generate_by_prefix(self, event: AstrMessageEvent):
        raw_input = (event.message_str or "").strip()
        if not raw_input.startswith("收录生成"):
            return
        event.stop_event()
        yield event.plain_result(self.runtime.oneshot_generate(raw_input[len("收录生成"):].strip()))

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def autofix_by_prefix(self, event: AstrMessageEvent):
        raw_input = (event.message_str or "").strip()
        if not raw_input.startswith("收录修复"):
            return
        event.stop_event()
        yield event.plain_result(self.runtime.autofix_opencli(raw_input[len("收录修复"):].strip()))

    async def _run_ingest(self, raw_input: str, event: AstrMessageEvent):
        report = self.runtime.ensure_vault()
        attachment_ingest_note, attachment_wiki_note = self.runtime.collect_attachments(event)
        effective_input = raw_input
        stripped = raw_input.strip()
        if stripped in {"收录", "/收录", "/wiki_ingest", "/vault_ingest"} and attachment_ingest_note:
            effective_input = f"{raw_input}\n{attachment_ingest_note}"

        parsed = self.runtime.ingest_service.parse_command_text(raw_input=effective_input)
        if attachment_ingest_note and attachment_ingest_note not in parsed.body:
            parsed.body = f"{parsed.body}\n\n{attachment_ingest_note}".strip()
        parsed.body = self.runtime.preprocess_ingest_body(parsed.body)
        provider = self.context.get_using_provider(umo=event.unified_msg_origin)

        if not provider:
            generated = self.runtime.ingest_service.build_fallback_generation(parsed)
            return self.runtime.ingest_with_generated(
                raw_input=effective_input,
                generated=generated,
                attachment_markdown=attachment_wiki_note,
            )

        ai_config_text = self.runtime.ingest_service.load_ai_config_text(report.vault_root)
        skill_context = self.runtime.get_ingest_skill_context()
        system_prompt, prompt = self.runtime.ingest_service.build_llm_prompt(
            ai_config_text=ai_config_text,
            raw_body=parsed.body,
            skill_context=skill_context,
        )
        try:
            llm_resp = await provider.text_chat(prompt=prompt, context=[], system_prompt=system_prompt)
            answer = getattr(llm_resp, "completion_text", "") or ""
            if not answer and getattr(llm_resp, "result_chain", None):
                answer = str(llm_resp.result_chain)
            generated = self.runtime.ingest_service.parse_llm_output(answer)
        except Exception as exc:
            logger.warning("ai ingest fallback: %s", exc)
            generated = self.runtime.ingest_service.build_fallback_generation(parsed)

        return self.runtime.ingest_with_generated(
            raw_input=effective_input,
            generated=generated,
            attachment_markdown=attachment_wiki_note,
        )
