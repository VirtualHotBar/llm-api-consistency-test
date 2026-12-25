# MiniMax 与 SophNet 的同协议对照计划

两端分别使用各自的账号，通过独立 GitHub 托管任务，按 [plan.json](plan.json) 的固定次序逐条调用。两边允许同时运行，不保证地区、时刻、网络或账号设置一致。每端发送 24 条，最多合计 48 条，每端的最大生成量为 17,152 token。无自动重试。运行模式 live 表示真实调用，offline 只验证流程。两端均为非流式 Chat Completions，不执行模型返回的工具调用。

- [MiniMax 官方说明](https://platform.minimaxi.com/docs/api-reference/text-openai-api.md) 采用 `https://api.minimax.cn/v1/chat/completions`。
- [SophNet 模型详情页](https://www.sophnet.com/model/detail?model=MiniMax-M4) 采用 `https://www.sophnet.com/api/open-apis/v1/chat/completions`。
- 同一序号的请求体在两个服务端完全相同。每组中 MiniMax-M4 和 MiniMax-M3 的请求仅替换 model。相邻组交换型号先后顺序。固定消息，未指定 temperature、top_p 或 seed。
- 每一格只调用一次。每个现象先看原厂端能否区分两种型号，再对照 SophNet 同型号实际表现。记录相同、不同、缺失和错误，不把各项加总成身份分数。

## 指标

| 组别 | 观察项 | 单次最大生成 token |
| --- | --- | ---: |
| B0–B3 | 基线前缀、16 个预组合 é、16 个分解形式 e 加 U+0301、带空格和制表符的中英混排。比较同端同型号减去基线后的净输入量。 | 96 |
| P1、P2 | 低推理档，先只请求 logprobs，再加入 top_logprobs=5。分别记录字段状态、是否有非空有限非正数值、条目及候选数量。 | 256 |
| T1 | 强制调用一次 record_reading，按工具名称、调用次数、JSON 参数中的 station 与整数 value 分别核对。 | 512 |
| J1 | 指定 response_format 为 json_object，检查是否只含数值为 1 的 flag。 | 512 |
| D0–D2 | 同一问题省略 reasoning_effort，或设置 low 与 max。分别记录思考、生成、正文长度及截断。 | 2048 |
| D3 | 在同一问题上显式设置 thinking.type 为 disabled，记录拒绝、正常回答或其他状态，单列业务码 2013。 | 512 |

本表编号仅用于这一轮。它们与以前批次的同名编号含义不完全相同。B1、B2 属于自构题，未取得原指纹检测的完整题库及评分器。

## 判断边界

[原厂模型矩阵](https://platform.minimaxi.com/docs/guides/text-models-matrix.md) 列明 M4 强制开启自适应思考，默认 max；M3 可以禁用思考，不支持调节深度。[SophNet 的通用 API 参考](https://www.sophnet.com/docs/component/API.html) 列出了概率参数，但该页入口与模型页不同。原厂未列出的参数、返回 400 或请求成功但字段缺失，都只能按实记录。对方可能有自己的兼容层。输出长短、回显名称、工具调用或接口拒绝策略均无法单独证明实际推理模型身份。

完整表示计划执行完，HTTP 400、422 和响应中的业务拒绝码 2013 可按计划保留并继续，仍计入失败数。其他 HTTP 错误、网络或解析错误中止该端。长度截断的输出保留但不判同异，输入计量仍可用。未返回的字段不补零。若遇到半程失败，另一端继续封存，缺失行不补造。

公开产物仅含固定请求体、计量、状态、布尔判据和摘要。内容字段以 UTF-8 计算 SHA-256。request_id_sha256 来自 JSON 顶层 id，x_request_id_sha256 来自响应头。原始 ID、回答、思考内容、工具实参和错误原文不公开。签名可以核对工作流来源及产物完整性，不是服务商对响应或模型身份的证明。
