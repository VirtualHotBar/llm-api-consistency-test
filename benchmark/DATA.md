# MMLU-Pro 英文十选一小样本

本目录的 `questions.json` 包含 32 道题，编号 B01 至 B32。评测时只将每条记录中的 `prompt` 发给模型，`answer` 留在本地评分。原始标注沿用发布方答案，未逐题独立求解。该样本只覆盖四个学科的短题，单字母作答也不同于论文的评测流程。请单独报告样本得分，不与完整榜单直接比较。

## 数据与许可

数据来自 Wang 等人发布的 [TIGER-Lab/MMLU-Pro](https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro) 的 test 划分，固定在提交 `b189ec765aa7ed75c8acfea42df31fdae71f97be`。可核对[该版本数据卡](https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro/raw/b189ec765aa7ed75c8acfea42df31fdae71f97be/README.md)、[文件清单及 LFS SHA-256](https://huggingface.co/api/datasets/TIGER-Lab/MMLU-Pro/tree/b189ec765aa7ed75c8acfea42df31fdae71f97be/data)和[论文](https://arxiv.org/abs/2406.01574)。

发布方在 Hugging Face 数据卡中标注 MIT。所选项目仅来自标记为 `ori_mmlu-*` 的原始 [MMLU](https://huggingface.co/datasets/cais/mmlu) 题目，该数据卡亦标注 MIT。[原始 MMLU 的版权与许可声明](https://github.com/hendrycks/test/blob/master/LICENSE) 随附于 `mmlu-LICENSE`。本抽样脚本独立编写，未使用作者 GitHub 仓库的评测代码。

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| [test.parquet](https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro/resolve/b189ec765aa7ed75c8acfea42df31fdae71f97be/data/test-00000-of-00001.parquet) | 4,144,185 | `0e24a191921c2f453518a537a8b2117bd137e7714d4ef1565e9ba06c1ecb9ad8` |
| questions.json | 16,494 | `a7f4789648537ba97676b9720425f5180ec3ae24f36a908db10b663364b8483d` |

## 抽样与复现

原始 test 含 12,032 条记录。选择有 10 个互异且有效选项的原始 MMLU 来源题，排除计算机安全来源和涉及图表、化学、安全风险或组合判断等关键词的题目。完整规则见 `sample.py` 的 `EXCLUDE` 和 `eligible_prompt`。拼入原文、A 至 J 选项和作答指令后，仅保留少于 850 个字符的 ASCII 提示词，最终长度为 191 至 811 个字符。

分层后的数学、计算机科学、物理、工程各有 478、56、176、39 道候选。以 `20261227` 为固定种子，对每个原始编号构造 ASCII 字符串 `20261227:question_id`，按 SHA-256 摘要从小到大排序。各层取前 8 题，再按上述学科顺序轮流各取 1 题，前 8 题各科恰好 2 题。抽样不使用模型输出、正确率或答案值。脚本会校验答案字母与原始答案索引一致。

在本目录使用 Python 3.13 和 DuckDB 1.4.4 复现。缺少原始 Parquet 时，脚本会尝试从固定版本下载。也可以自行从上表下载并命名为 `test.parquet` 放到本目录。脚本会先校验文件哈希。

```bash
python3 -m venv --without-pip .venv
uv pip install --python .venv/bin/python duckdb==1.4.4
.venv/bin/python sample.py --output reproduced.json
sha256sum reproduced.json
```

复现成功时，`reproduced.json` 的 SHA-256 应与上表 `questions.json` 一致。
