DEFAULT_AI_CONFIG = """---
# AI 知识库配置

language: zh

triggers:
  ingest: ["加到 wiki", "记录下来", "保存这个"]
  query: ["wiki 里有没有", "总结一下", "查一下"]
  lint: ["lint wiki", "体检", "wiki 有啥问题"]

domains:
  - name: 消费研究
    description: 探店、测评、好物推荐、价格对比
  - name: 技能方法
    description: 教程、攻略、方法论、经验分享
  - name: 行业洞察
    description: 趋势分析、商业观察、行业报告
  - name: 生活方式
    description: 旅行、美食、穿搭、家居、健康
  - name: 观点思考
    description: 深度评论、思考、价值观输出
  - name: 创意灵感
    description: 设计、文案、营销案例、内容创作
  - name: 资源收藏
    description: 工具推荐、书单、课程、资源清单

polish:
  strip_patterns: ["绝绝子", "yyds", "安利", "种草", "宝藏"]
  keep_subjective: true
  output_language: zh

lint_checks:
  index_consistency: true
  broken_links: true
  see_also_links: true
  fact_contradiction: false
  orphaned_pages: false
  missing_cross_refs: false
---

# AI 知识库配置

编辑上方配置区域即可调整知识域、触发词和体检规则。
"""

DEFAULT_INDEX = """# Wiki Index

> 由插件自动维护。每篇文章一行，按主题分组。
"""

DEFAULT_LOG = """# Wiki Log

> 由插件自动维护。按时间追加记录操作。
"""

DEFAULT_USAGE = """# 使用指南

这是一套由 AstrBot 维护、由 Obsidian 打开的本地 Markdown 知识库。

## 目录说明

- `raw/`：原始素材，只追加不回写
- `wiki/`：整理后的笔记
- `assets/`：图片等资源

## 后续能力

- 收录素材到 wiki
- 按索引查询知识
- 检查索引和内部链接
"""
