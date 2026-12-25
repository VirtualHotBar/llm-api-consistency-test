# MiniMax-M4 与 M3 配对采样计划

本轮在采样前固定了 48 条请求的内容、先后顺序、最大输出量和计量口径。两家 RFC 3161 时间戳机构分别于 2026-12-25 05:18:41 和 05:18:43 UTC 签署了摘要清单。清单同时列出一个 18 条的缩小方案，本轮只执行 48 条，不把缩小方案另跑一遍。

## 预先约定的条件

同一 SophNet 账号、同一 GitHub 托管任务、固定 `www.sophnet.com/api/open-apis/v1/chat/completions`，HTTPS，串行、非流式，单条 user 消息，未传 temperature 和 seed，不重试。使用模型页示例的大写拼法。请求体从 [计划明细](plan-48.json) 中的 body 对象按 UTF-8、键名排序、紧凑 JSON 编码。完整 JSONL 在采集后归档，每个响应只公开计量和摘要。真实 API 可能计费。

| 问题 | 模型与请求条件 | 次数 |
| --- | --- | ---: |
| D1、D2、D3 | MiniMax-M4 分别省略 reasoning_effort、low、high、max | 3 × 4 × 2 |
| D1、D2、D3 | MiniMax-M3 分别省略 reasoning_effort、low | 3 × 2 × 2 |
| P1 | MiniMax-M4 low，分别不传概率字段、只传 logprobs=true、再加 top_logprobs=5 | 3 × 3 |
| P1 | MiniMax-M3 low，logprobs=true、top_logprobs=5 | 3 |

开放题上限 2048，P1 上限 256，合计最多请求 76,800 个生成 token，另计输入。开放题第二轮倒序，P1 穿插。首个 400 或 422 仍记录并继续，属于请求条件被拒的观测。其他非 200、网络或解析错误即停，不自动补样。complete 表示计划执行完毕，仍须看 succeeded、failed、HTTP 状态和每条记录。

## 解释规则

- P1 为固定单一答案。按条件分别报告 HTTP 状态、JSON 正确性、logprobs 缺失、null 或有值及条目数量。只有显式请求该字段的样本才用于评价概率返回。P1 不计入开放题统计。
- 开放题按同题、同轮比较 M4 默认与 max、low 与 high、M3 默认与 low、M4 默认与 M3 默认。统计每组可用数、中位数、范围及逐对方向。保留所有异常、缺失与截断，缺失不补零。对 length 等截断既列出原记录，也排除出完整配对比较。额外统计正文和独立思考字段的长度，核对计量是否自洽。
- 原厂的 [模型矩阵](https://platform.minimaxi.com/docs/guides/text-models-matrix.md) 与 [Chat 参数说明](https://platform.minimaxi.com/docs/api-reference/text-openai-api.md) 列明 M4 默认 max，M3 不支持深度调节。SophNet [通用接口文档](https://www.sophnet.com/docs/component/API.html) 列了概率参数和 low、medium、high 三档，但使用 api.sophnet.com；本轮采用 [M4 详情页](https://www.sophnet.com/model/detail?model=MiniMax-M4) 的另一入口。分别看待这两份材料。
- 这是服务输出对照。参数差异、默认行为或模型回显均不能证明实际加载的模型。样本量小，时段和服务端配置无法完全控制。与 4096 上限的小写模型名历史批次分开，不合并统计。

## 复核

在仓库根目录执行以下命令。清单还含两批先前公开证据和文档快照摘要，下面仅核验这次计划对应的条目。原厂网页随时间可能变化，网页快照摘要不等于厂商签名。

```sh
set -eu
(cd paired-plan
  grep '  ./plan-.*json$' SHA256SUMS | sha256sum -c -
  for tsa in digicert sectigo; do
    openssl ts -verify -data SHA256SUMS -in "manifest-$tsa.tsr" -CAfile /etc/ssl/certs/ca-certificates.crt
  done
)
python3 -m unittest discover -v
```

GitHub Actions 的 Collect and attest paired evidence 工作流默认为离线模拟，手动选择 live 需要独立环境审批。下载最终产物的两个文件，使用运行页列明的提交 SHA 和对应版本的校验器。读取 18 条方案时相应改动 size。

```sh
set -eu
REPO=VirtualHotBar/llm-api-consistency-test
COMMIT=FULL_COMMIT_SHA
gh attestation verify paired-evidence.tar.gz -R "$REPO" \
  --signer-workflow "$REPO/.github/workflows/paired.yml" \
  --source-digest "$COMMIT" --deny-self-hosted-runners --bundle paired-evidence.sigstore.json
python3 verify_paired.py paired-evidence.tar.gz --mode live --size 48
```

request_id_sha256 对应 JSON 顶层 id，x_request_id_sha256 对应 HTTP 响应头，缺失值为 null。工作流未公开任何原始编号、密钥、回答或思考正文。采样前计划的时间戳与执行后工作流的证明共同用于核对顺序，不替代服务端日志。
