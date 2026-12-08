---
name: pr-principles
description: 当用户要求提 PR、推送分支、处理 PR review 意见（如 CodeRabbit 评论）、与评审机器人对线、或决定某个 review 意见该不该改时使用。也用于合并上游冲突、处理"要不要改这个 bug"的取舍。
---

# PR 与代码评审原则

**第一步：用 read 工具完整读取 `E:\Documents\deepseek-harness\shared\pr-principles.md`，然后严格遵守其中的原则。**

那份文件是唯一真源，所有项目共用。本 skill 只负责触发，不重复内容。

## 适用场景

- 用户说"提 PR"、"推上去"、"push"
- 需要处理 PR 上的 review 评论（CodeRabbit 等机器人）
- 需要与机器人对线、回复它的意见
- 需要判断某个 review 意见该不该改
- 合并上游 main 出现冲突
- 用户问"这个 bug 要不要修"

## 本项目的附加约束（ok-ap）

- 所有 GitHub 网络操作走代理 `http://127.0.0.1:10808`，**不要**用 `-c http.proxy= -c https.proxy=` 绕过。
- 推送 PR 用 fork `Oran0721/ok-ap`，分支 `feat/combat-force-on-skill-key` 对应 PR #124。
- 本项目测试基线：894 项通过、3 跳过；`tests/test_release_workflow.py` 的 2 个 `git clone` 用例在本机 Windows 大小写环境稳定失败，属于已知环境问题。
- 改动后跑测试用 `.venv\Scripts\python.exe -m unittest discover -s tests -q`。
