# IFEval 六道开放题的出处与评分

题目来自 [Google Research 的 IFEval 原始输入](https://github.com/google-research/google-research/blob/e6890f85757dd84e27ca6df2dd30651dafad28e0/instruction_following_eval/data/input_data.jsonl)。固定提交为 `e6890f85757dd84e27ca6df2dd30651dafad28e0`。原文件共 541 行，207,111 字节，SHA-256 为 `67ffeee0fcb87c317c5b08a2de85557b4a7e96ada6178aa645b4954fe4b53d49`。

[Google 官方数据卡](https://huggingface.co/datasets/google/IFEval) 标注 Apache-2.0。[上游许可原文](https://github.com/google-research/google-research/blob/e6890f85757dd84e27ca6df2dd30651dafad28e0/LICENSE) 随附于 `IFEval-LICENSE`。上游评分代码声明 Copyright 2026 The Google Research Authors。这里只抽取六条记录，按下表顺序将 JSONL 转成 JSON 数组，保留四个原字段及其值。评分器用 Python 标准库独立实现这六条严格检查。

## 选择方法

人工选取仅含一条可自动判断指令的开放题。优先考虑短回答、题材变化和判分规则覆盖，排除需要语言识别、分句、命名人物、邮箱、网址或敏感主题的题目。六题都没有强制长回答要求。这个小样本用于观察指定形式是否满足，不能推算完整 IFEval 成绩，也不判断内容是否准确、切题或有创意。

| 原 key | 原文件行号 | 主题 | 严格检查 |
| --- | ---: | --- | --- |
| 32 | 418 | 五行打油诗 | 不含英文逗号 |
| 3595 | 500 | 玫瑰短诗 | 不含两个指定的完整单词，忽略大小写 |
| 281 | 347 | XML 笑话 | 去除首尾空白后有两个英文双引号分别包住首尾 |
| 3057 | 393 | 反函数谜语 | 存在用两层尖括号包住的非空单行标题 |
| 2195 | 217 | 训犬步骤 | 星号或短横线列表项合计恰好三条 |
| 1246 | 47 | 产品描述诗模板 | 出现 P.P.S 标记，忽略大小写，原规则允许出现在中间 |

按表中 key 从原始输入依次提取即可复现。令 `rows` 为以整数 key 索引的原记录，选取 `[rows[k] for k in (32,3595,281,3057,2195,1246)]`，使用 `json.dumps(data, ensure_ascii=False, indent=2)` 并加一个换行，以 UTF-8 编码。所得 `ife_cases.json` 的 SHA-256 应为 `0c558101787eb1307a509a098c692af9f45c44bea4c735318f8109f11983aa75`。

## 验证

调用 `ife_score.strict(q, text)`，其中 q 为完整记录，text 为模型最终回答原文。空白回答按[官方严格评分入口](https://github.com/google-research/google-research/blob/e6890f85757dd84e27ca6df2dd30651dafad28e0/instruction_following_eval/evaluation_lib.py#L75-L104)判失败。其他规则对应[原版检查类](https://github.com/google-research/google-research/blob/e6890f85757dd84e27ca6df2dd30651dafad28e0/instruction_following_eval/instructions.py)和[指令注册表](https://github.com/google-research/google-research/blob/e6890f85757dd84e27ca6df2dd30651dafad28e0/instruction_following_eval/instructions_registry.py)。仅实现这六题所用条件。

在本目录执行 `python3 -B -m unittest -v test_ife_score.py`。交付前以 Python 3.13 对照固定版本原版 `test_instruction_following_strict`，每题输入 30 个固定样例和 1,000 个按种子 20261227 合成的字符串，共 6,180 次布尔结果一致。
