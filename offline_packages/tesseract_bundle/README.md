# Tesseract 离线安装包

这个目录用于在 `Windows`（微软系统）上离线安装：

- `Tesseract`（OCR 引擎）
- `chi_sim`（简体中文语言包）
- `eng`（英文语言包）
- `jpn`（日文语言包）
- `kor`（韩文语言包）
- `pytesseract`（Python OCR 库）
- `Pillow`（Python 图像库）

## 目录结构

```text
tesseract_bundle/
├── downloads/
│   ├── tesseract-ocr-w64-setup-5.5.0.20241111.exe
│   ├── python/
│   └── tessdata/
├── install_tesseract_offline.ps1
└── README.md
```

## 安装方法

### 方法一：用脚本装

在 `PowerShell`（命令行）里进入这个目录后运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\install_tesseract_offline.ps1
```

### 方法二：手动装

1. 双击运行 `downloads\tesseract-ocr-w64-setup-5.5.0.20241111.exe`
2. 安装完成后，把 `downloads\tessdata` 里的语言文件复制到：

```text
C:\Program Files\Tesseract-OCR\tessdata
```

3. 安装 Python 依赖：

```powershell
python -m pip install --no-index --find-links .\downloads\python pytesseract Pillow packaging
```

## 安装后检查

```powershell
tesseract --version
python E:\diydemo\obsidian_astrbot\astrbot_plugin_obsidian_vault\selfcheck.py
```

理想结果：

- `tesseract`（OCR 引擎）可用
- `ocr-python`（Python OCR 库）可用

## Included OCR Languages

- `chi_sim`（简体中文）
- `eng`（英文）
- `jpn`（日文）
- `kor`（韩文）

## 说明

- 这是给 `64 位 Windows`（64 位微软系统）准备的离线包
- 当前插件里的图片 `OCR` 会优先使用这套本地能力
