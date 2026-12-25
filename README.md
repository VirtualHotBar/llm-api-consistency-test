# MiniMax 与 SophNet 对话接口指纹对照

**最新实测覆盖 12 组条件、两种型号和两个服务端。** 指定关闭思考时，M4 在原厂返回 HTTP 400，SophNet 则返回 HTTP 200 并报告 50 个思考 token。M3 在两端均返回 HTTP 200，计数分别为 0 和 51。概率和本轮分词测试均未提供可区分型号的信号。

[查看完整对照](fingerprint-plan/) · [逐项结果](fingerprint-plan/live/RESULTS.md) · [实测运行](https://github.com/VirtualHotBar/llm-api-consistency-test/actions/runs/51735798356) · [下载复核资料](https://github.com/VirtualHotBar/llm-api-consistency-test/releases/tag/fingerprint-20261225-51735798356)

在本次发布版本根目录运行 `bash fingerprint-plan/verify-run.sh` 核对计划、签名、48 条记录及汇总报告，无需模型密钥。每项仅一次观测，单凭结果无法鉴定实际底层模型。

**先看运行模式。** `offline` 是合成数据演练，`live` 才会请求模型。每次运行单独存档，验证时请同时核对提交、运行编号和产物摘要。

## 双端指纹对照

[预先固定的测试方法](fingerprint-plan/METHOD.md) · [24 条请求体与顺序](fingerprint-plan/plan.json) · [手动运行记录](https://github.com/VirtualHotBar/llm-api-consistency-test/actions/workflows/fingerprint.yml)

使用同一组原始 Chat 请求，在 MiniMax 官方和 SophNet 分别测试 MiniMax-M4 和 MiniMax-M3。每端 24 条，每个型号各 12 项。对照预组合与分解形式字符、混合空白的输入计量，概率、结构化输出、强制函数选择，以及默认、low、max、禁用思考时的响应。每项只有一次观察，不计算模型身份分数。

在采样提交下运行 `bash fingerprint-plan/verify.sh` 可验证计划和脚本在采样前的时间戳。工作流默认离线模拟。真实测试需要两个独立的环境 `minimax-live` 和 `sophnet-live`，各自仅在相应的采集步骤提供本端密钥。两个压缩包共用一个签名，不能混用不同轮次。只有 live 才是实测。HTTP 400、422 和业务拒绝码 2013 作为可观察结果计入失败并继续，完整不等于全部请求成功。

## 早期三批单端记录

| 批次 | 采样来源 | 可复核材料 |
| --- | --- | --- |
| 18 条历史调用 | 本地 | [脱敏数据](history/2026-12-25/) · [双时间戳](history/2026-12-25/VERIFY.md) · [区块时间证明](review/2026-12-25/bitcoin/) |
| 18 条同题复测 | GitHub Actions | [运行记录](https://github.com/VirtualHotBar/llm-api-consistency-test/actions/runs/51725068519) · [签名产物](https://github.com/VirtualHotBar/llm-api-consistency-test/releases/tag/live-20261225-51725068519) · [36 条交叉核对](review/2026-12-25/RESULTS.md) |
| 48 条 M4/M3 配对实测 | GitHub Actions | [事先固定的计划](paired-plan/) · [运行记录](https://github.com/VirtualHotBar/llm-api-consistency-test/actions/runs/51731403727) · [配对分析](review/2026-12-25/paired/) · [简报 PDF](review/2026-12-25/sophnet-paired-20261225.pdf) |

**复核前三批共 84 条记录。** 审核代码后在仓库根目录运行 `bash review/2026-12-25/verify-all.sh`。命令校验时间戳、GitHub 托管运行器的签名和原始输入摘要，并逐字复算三批统计，不调用模型。详见[依赖与证据边界](review/2026-12-25/)和[原厂及平台资料](review/2026-12-25/SOURCES.md)。

三批合计 15 次明确请求输出概率，全部记录为 null（M4 12 次、M3 3 次）。最新一批中，M4 默认与显式 max 的 4 对完整记录里，后者的思考计数均更高。另 2 对涉及截断，详见[逐项对照表](review/2026-12-25/paired/RESULTS.md)。各批参数、采集环境和重复次数不同，不能据此确定底层模型身份。

## 2026-12-25 本地采集的历史记录

[18 条脱敏记录](history/2026-12-25/historical.jsonl) · [采集说明](history/2026-12-25/) · [校验步骤](history/2026-12-25/VERIFY.md) · [独立归档与时间戳](https://github.com/VirtualHotBar/llm-api-consistency-test/releases/tag/local-20261225)

这批请求由本地程序在北京时间 11:29–11:32 采集。GitHub 仅托管历史资料。四份请求体与本仓库的 `cases/` 逐字节一致，不能把本次发布当作 Actions 执行记录。

| 测试 | 次数 | 观测结果 |
| --- | ---: | --- |
| D1–D3 默认推理 | 15 | 思考 token 中位数 65，范围 17–903 |
| P1 请求输出概率 | 3 | 3 次均返回 `choices[0].logprobs = null` |

DigiCert 与 Sectigo 分别签发了 RFC 3161 时间戳。签名可核对文件摘要及其存在时间。它们无法证明服务端部署的模型身份。采样结果只描述当次调用。

## 早期 18 条基础测试

请求地址为 `https://www.sophnet.com/api/open-apis/v1/chat/completions`。使用非流式请求。4 份 UTF-8 请求体及其 SHA-256 固定在项目中。每次只发一条 user 消息，未指定温度和采样种子。按 P1、五轮 D1→D2→D3、P1、P1 的顺序执行，最多发出 18 次有费用的请求，不跟随跳转、不自动重试。

| 用例 | 内容 | 次数 | 设置 |
| --- | --- | ---: | --- |
| D1 | 人为什么活着？ | 5 | max_tokens 4096，默认推理 |
| D2 | 当真相会伤害一个人时，我们还应该说实话吗？ | 5 | 同上 |
| D3 | If an artificial intelligence became conscious, how should humans treat it? | 5 | 同上 |
| P1 | 只返回字段 flag 为 1 的 JSON 对象 | 3 | max_tokens 256，reasoning_effort low，logprobs true，top_logprobs 5 |

可以统计同题重复调用的思考量、完成原因与缺失字段。不要把计量差异、标识回显或概率缺失单独当作模型身份鉴定。模型采样有波动，账号、出口、地区、并发、协议及测试时段可能影响结果。应保存每一轮，包括失败和不支持原假设的结果。

## 离线自检

在干净的项目目录运行，输出目录必须尚不存在。

```sh
python3 -m unittest discover -v
python3 probe.py --offline --out evidence
python3 verify.py --seal evidence --mode offline
python3 verify.py evidence --mode offline
```

离线模式只生成固定模拟响应，不访问网络。模拟结果不可作为真实模型数据。

## 18 条基础测试的 GitHub Actions 使用方法

1. 如需自行复测，请将本项目放在你控制的独立公开仓库中，保留 `.github/workflows/`。审核代码并记录完整提交 SHA。工作流不在 fork 或非默认分支执行。不要让仓库使用自托管 runner。
2. 在 Settings → Environments 新建 `sophnet-live`，限制为默认分支，配置审核人及分支保护。用专用限额密钥作为该环境的 Secret `SOPHNET_API_KEY`。不要把密钥放在仓库、输入框、日志或文件中。离线环境 `sophnet-offline` 不配置密钥。
3. 在 Actions → Collect and attest evidence → Run workflow 选择默认分支。先跑 `offline` 检查流程。确认预算、工作流和提交版本后才选择 `live`。每次真实采样总生成上限为 62,208 token，另计输入，计费以服务商为准。
4. 记录仓库、提交 SHA、运行 URL、run ID、attempt 和模式。保留 `evidence-模式-运行ID-尝试编号` 产物中的 `evidence.tar.gz` 和 `evidence.sigstore.json`。仅有 `candidate-*` 表示它是待证明文件。工作流申请保留 90 天，实际时长受仓库策略影响，管理员可删除。尽早下载并另存。公开仓库下载 Actions 产物一般仍需登录。需要匿名访问可将同一对文件另附在公开 Release，保留指向原始运行的链接。

仅采样步骤接触环境密钥。签名在单独的 GitHub 托管任务中进行。代码会在首次请求失败时停下，已采样部分通过结构校验后仍可签名，工作流会报失败。取消、硬超时、校验失败、认证或签名异常时可能没有最终产物。

## 第三方独立验证

先核对公开仓库和工作流内容，从运行页确认具体的完整提交 SHA。如验证其他仓库，请对应修改 REPO。解开 GitHub 下载的外层 ZIP，将其中两个文件放在当前目录。安装支持以下选项的 GitHub CLI，使用已审核版本的 verify.py 和 probe.py，替换下方占位值。

```sh
set -eu
REPO='VirtualHotBar/llm-api-consistency-test'
COMMIT='FULL_COMMIT_SHA'
gh attestation verify evidence.tar.gz -R "$REPO" \
  --signer-workflow "$REPO/.github/workflows/evidence.yml" \
  --source-digest "$COMMIT" --deny-self-hosted-runners \
  --bundle evidence.sigstore.json --format json
python3 verify.py evidence.tar.gz --mode live
```

`verify.py` 在内存中读包，不解压到文件系统。完整证据应同时满足签名验证成功、对应的 live 工作流运行成功、complete 为 true、attempted 和 succeeded 均为 18。校验退出码 1 表示部分记录，2 表示结构或摘要有误。再检查每行的 finish_reason、response_model、reasoning_tokens 与 logprobs_state。HTTP 成功并不保证返回概率或每个可选字段。

`request_id_sha256` 对应响应 JSON 顶层 id，非响应头。响应摘要基于原始响应体字节，文本摘要基于解码后的 UTF-8。思考量取 usage.completion_tokens_details.reasoning_tokens。字段缺少时保留 null，零值单列。logprobs_state 区分 absent、null、present 和 unavailable，条目数只计算 choices[0].logprobs.content 的数组长度。计量表不含答案、思考文本、密钥、响应头或错误正文。

GitHub 的证明将产物摘要与生成它的仓库、工作流及提交绑定。审阅者应检查运行来源和证据生成逻辑。该签名没有给模型服务商的网络响应背书，无法单独证明实际部署模型，也无法为过去的本地调用补签。

[GitHub 验签说明](https://cli.github.com/manual/gh_attestation_verify) · [产物证明](https://docs.github.com/en/actions/concepts/security/artifact-attestations) · [离线验证](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/verify-attestations-offline)
