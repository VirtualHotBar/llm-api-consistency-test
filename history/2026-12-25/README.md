# SophNet MiniMax-M4 历史调用记录

北京时间 2026-12-25 11:29 至 11:32，使用独立付费账号，向 https://www.sophnet.com/api/open-apis/v1/chat/completions 发送非流式请求。采集端在本地运行。这里发布的是脱敏的历史计量摘录，未在 GitHub 执行这批请求。请求模型名为 minimax-m4，响应字段为 MiniMax-M4。

inputs 下保存四个请求体。historical.jsonl 中 D1、D2、D3 各 5 条，思考 token 中位数为 65，范围 17 至 903。P1 单独 3 条，显式请求 top_logprobs=5 且 logprobs=true，三次 choices[0].logprobs 均为 null。全部 18 条 HTTP 200，均以 stop 结束。各题输入均计数一致。思考量取 usage.completion_tokens_details.reasoning_tokens。耗时以采集时精度保留，原 PDF 先取整毫秒再换算为秒。日志时间为采集结束时间，带 Z 的时间采用 UTC。

响应体及其正文、服务端请求编号仅提供 SHA-256。response_sha256 取采集端保存的完整响应文本 UTF-8 字节，output_sha256 取解码后的 message.content，x_request_id_sha256 取响应头 x-request-id 的值。未发布身份、鉴权、原始编号、回答和思考文本。持有原始材料者可用这些摘要对照。公众可以重算这里提供的输入和各项统计，无法仅从摘要验证响应内容或服务端模型身份。

校验命令见 VERIFY.md。attachment.sha256 是当时备好的附件版本摘要。proofs/attachment-*.tsr 可直接用摘要验证，PDF 本身未随包提供。没有已发送邮件原始报文，无法证明实际附件、发送时间、投递或收件状态。RFC 3161 回执证明相应摘要在签发时已存在，不能代替平台日志或平台对响应的数字签名。OTS 文件是补充提交记录，须另查链上确认状态。
