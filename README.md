# Obsidian Vault

一个给 `AstrBot` 用的本地知识库插件。

它会维护一套 `Markdown` 目录，你可以直接用 `Obsidian` 把这个目录当作 `Vault` 打开。

## 项目来源

这个插件改造自原项目：

- `Obsidian-OpenCode-Knowledge`（原项目地址：`https://github.com/mildniu/Obsidian-OpenCode-Knowledge`）

当前仓库是在原思路基础上，改造成适配 `AstrBot` 的本地知识库插件版本。

## 当前能力

- `/vault_init`：初始化知识库目录
- `/vault_status`：查看知识库状态
- `/vault_skills`：查看插件内置的 skill
- `/vault_doctor`：检查 `opencli` 和 `defuddle` 环境
- `/wiki_ingest 内容`：收录文本到知识库，标题和整理稿默认由模型生成
- `收录 内容`：以自然语言前缀收录，标题自动生成
- `/wiki_query 问题`：根据当前 `wiki/index.md` 检索并回答
- `收录查询 问题`：以自然语言前缀查询
- `/wiki_search 问题`：直接使用 `opencli` 联网搜索
- `收录搜索 问题`：以自然语言前缀联网搜索
- `/wiki_browser 链接`：直接调用 `opencli browser` 打开页面
- `收录浏览 链接`：以自然语言前缀打开页面并读取状态
- `/wiki_explore 链接 | site名`：直接调用 `opencli explore`
- `收录探索 链接 | site名`：以自然语言前缀探索站点
- `/wiki_generate 链接 | goal`：直接调用 `opencli generate`
- `收录生成 链接 | goal`：以自然语言前缀生成适配器
- `/wiki_autofix site command`：直接调用 `opencli` 诊断入口
- `收录修复 site command`：以自然语言前缀进入自动修复入口
- `/wiki_query_archive 问题`：查询后把回答归档到 `wiki`
- `/wiki_lint`：检查索引和基础坏链

## 目录约定

初始化后会生成这些内容：

```text
Vault/
├── .astrbot/
│   └── AI_CONFIG.md
├── raw/
├── wiki/
│   ├── index.md
│   ├── log.md
│   └── 使用指南.md
└── assets/
```

## 离线安装包

仓库里已经附带一套 `Windows`（微软系统）离线 `OCR` 安装包，目录是：

- `offline_packages/tesseract_bundle`

里面包含这些内容：

- `Tesseract`（OCR 引擎）安装程序
- `chi_sim`（简体中文）、`eng`（英文）、`jpn`（日文）、`kor`（韩文）语言包
- `pytesseract`、`Pillow`、`packaging` 的离线 `Python`（编程语言）依赖包
- `install_tesseract_offline.ps1`（离线安装脚本）

如果目标机器不能联网，可以直接使用这套离线包完成图片 `OCR` 环境安装。

## 说明

- `raw/` 只保存原始素材
- `wiki/` 保存整理后的笔记
- `assets/` 保存图片等资源
- `.astrbot/AI_CONFIG.md` 保存知识库整理规则，默认放到隐藏目录里，避免在根目录被误改
- 有模型提供商时，`收录 内容` 会自动生成标题、主题和整理后的 wiki 正文
- 如果收录的是网页链接，并且环境里有 `defuddle`（网页正文提取工具），会先提取正文再整理
- 如果消息里带图片、文件、音频或视频，插件会尽量一起落到 `assets/ingest/<日期>/`，并在笔记里补 `Attachments`
- 普通上传文件目前优先支持内容抽取：`PDF`、`DOCX`、`XLSX`、`TXT`、`MD`、`CSV`
- 图片目前支持可选 `OCR`：如果环境里装了 `tesseract` 和 `pytesseract`，会先做本地识字，再把结果并入收录内容
- 默认 OCR 语言：`chi_sim+eng+jpn+kor`，也可以在插件配置里改成别的语言组合
- 如果 `AstrBot` 服务进程里找不到 `tesseract`，可以在插件配置里填写 `tesseract_cmd`（例如 `C:\Program Files\Tesseract-OCR\tesseract.exe`）
- 如果需要离线安装 `OCR` 环境，可以直接使用仓库里的 `offline_packages/tesseract_bundle`
- 同一主题下如果再次生成相同标题，默认会保守合并到已有 wiki，而不是直接新建第二篇
- 插件目录已经内置原项目的 `skill` 文件，目前主流程已接入 `obsidian-markdown` 和 `defuddle`
- `收录查询` 仍然优先查本地知识库；本地没命中时，会回退到 `smart-search + opencli`
- `收录搜索` 会直接走 `opencli` 联网搜索
- `收录浏览`、`收录探索`、`收录生成`、`收录修复` 已分别接到 `opencli-browser`、`opencli-explorer`、`opencli-oneshot`、`opencli-autofix`
- 没有模型提供商时，会回退到基础规则生成
- 这版先实现最小闭环，还没有做社媒抓取和复杂附件解析
