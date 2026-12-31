# 阿清互动绘本助手 · aqing-picture-book

> 适用于儿童原创故事构思、分龄写作、儿童视角审稿与改稿，以及绘本推荐、分镜试画和制作。主要面向 4～8 岁，可自定义年龄。能把生活故事、情绪成长、科普、历史、古诗文与教材原文做成可离线收听的中文亲子 HTML 绘本，内置六种画风和标准参考图，支持分角色配音、拼音、互动和纯阅读，验收后自动收录到原书架。

## 在线体验

- **我的书架（在线体验地址）**：[https://aqing-picture-books.app.workbuddy.host/我的书架.html](https://aqing-picture-books.app.workbuddy.host/%E6%88%91%E7%9A%84%E4%B9%A6%E6%9E%B6.html)

## 能做什么

- **分龄创作**：4～6 岁学前启蒙 / 7～8 岁小学阅读，可自定义年龄；分龄策略贯穿文案、互动、拼音与语速。
- **原文保护**：教材、古诗词、文言文与历史题材先核对底本与版本，逐字验收，不用自编文字冒充教材。
- **先审稿再制作**：儿童原创故事从孩子视角逐页试读，按十项标准检查因果、情绪、教育方式与图文表达，再出图配音。
- **六种画风与标准参考图**：`assets/styles/` 内置 01～06 六套画风单图与总览，统一 16∶9（新作默认 1440×810）。
- **离线亲子 HTML 绘本**：`scripts/build.py` 生成单文件 HTML，支持分角色配音、拼音、互动玩法、进度点与纯阅读模式，断网可打开。
- **验收后自动收录**：`scripts/check_book.py` 预检与终验、`scripts/bookshelf.py` 自动去重并收录到原书架。

## 何时不需要启动

仅写公众号文章，或单独赏析诗文时，无需启动本 skill。

## 下载与安装

- **完整 zip 包**：[aqing-picture-book.zip](https://github.com/lilian-lzl/aqing-picture-book/releases/download/v1.0.0/aqing-picture-book.zip)
- **仓库克隆**：`git clone https://github.com/lilian-lzl/aqing-picture-book.git`
- **安装方式**：解压 zip 后，将 `aqing-picture-book/` 目录放入你的 skills 目录（或直接把本仓库作为 skill 来源），确保 `SKILL.md` 位于该目录根部。

## 目录结构

```
.
├── SKILL.md                 # 主指令与全流程规范
├── agents/openai.yaml       # Agent 配置
├── references/              # 分龄、画风、故事、原文、配音、网页验收等细则
│   └── styles/01.md ~ 06.md # 六种画风档案
├── scripts/                 # build / check_book / bookshelf / 配音与审稿脚本
└── assets/                  # reader.html 等模板与 styles/ 画风参考图
```
