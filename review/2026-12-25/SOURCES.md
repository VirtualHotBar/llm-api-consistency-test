# 对照时采用的资料

以下是 2026-12-25 抓取时的说明。页面可能更新。两个服务商分别定义了自己的接口，不能将一方的参数说明当作另一方的模型承诺。

| 资料 | 可以据此核对什么 | 注意事项 |
|---|---|---|
| [SophNet 的 MiniMax-M4 模型页](https://www.sophnet.com/model/detail?model=MiniMax-M4) | OpenAI 示例请求地址为 `https://www.sophnet.com/api/open-apis/v1/chat/completions`，拼写为 `MiniMax-M4` | 早期两批请求写作 `minimax-m4`。新配对计划采用模型页大小写，仍使用同一地址。 |
| [SophNet 普通模型 API 参考](https://www.sophnet.com/docs/component/API.html) | 列出 `logprobs`、`top_logprobs`（0–20），以及 `reasoning_effort` 的 low、medium、high | 该文档列出的是 `https://api.sophnet.com/v1/chat/completions`。未在本次测试调用该地址，也未由该通用参数表证实每个模型均支持所有选项。 |
| [MiniMax 模型对比](https://platform.minimaxi.com/docs/guides/text-models-matrix.md) 和 [Chat 调用说明](https://platform.minimaxi.com/docs/api-reference/text-openai-api.md) | 原厂文档中 M4 强制开启自适应思考，默认 max，支持 low、medium、high、xhigh 和 max。M3 不支持深度调节。 | 配对计划将 max 作为探索性条件，保留拒绝或忽略的可能。不同长度不直接等于不同模型。 |
| [原厂 Chat 参考](https://platform.minimaxi.com/docs/api-reference/text-chat-openai.md) 和 [OpenAPI](https://platform.minimaxi.com/docs/api-reference/text/api/openapi-chat-openai.json) | 简单轮次可能没有独立思考文本，生成预算包含思考。当日 ChatCompletionReq 未列出 logprobs 或 top_logprobs。 | 未列出不能推断线上一定不支持。仅看到 null 也不能判断具体原因。 |
| [SophNet 价格页](https://www.sophnet.com/docs/component/fee.html#chatcompletion) | M3、M4 和 M4-Highspeed 分开列示 | 不依据价格推断底层权重。 |

## 资料如何留存

[预先签署的摘要清单](../../paired-plan/SHA256SUMS) 包含文档快照的 SHA-256。vendor/api.txt、m4.txt、m4-anthropic.txt、price.txt 是浏览器可见文本，分别采于 03:53–03:54 UTC。cn-matrix.md、cn-sdk.md、cn-openai.md、cn-openapi.json 为原厂公开文件，采于 05:10–05:11 UTC。公开包只发布文档链接、核对范围和存档摘要，未再分发完整网页。正文变更、界面语言与动态内容都可能导致复抓摘要不同。时间戳能够证明某个摘要清单当时已经存在，不能验证网页运营者提供了什么内容。

## 仍需由平台说明的问题

1. 模型页和通用文档的两个入口对 M4 的参数支持是否相同？是否支持返回标准 token 概率字段，返回 null 时代表什么？
2. 缺省档位、显式 low、high、max 最终各按什么设置执行？平台是否会转换、忽略或拒绝某些选项？
3. 计量口径如何定义？同题的推理计数和单独返回的思考文本之间是否存在摘要、隐藏或合并计量？
