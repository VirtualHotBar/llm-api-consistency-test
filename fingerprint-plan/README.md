# MiniMax 官方与 SophNet 同协议对照

[48 条逐项结果](live/RESULTS.md) · [复核简报 PDF](fingerprint-20261225.pdf) · [测试方法](METHOD.md) · [采样前提交](https://github.com/VirtualHotBar/llm-api-consistency-test/tree/79a9374cbb2f13d0340f1e0e3c4b8cd7b9fdcbd5) · [实测运行](https://github.com/VirtualHotBar/llm-api-consistency-test/actions/runs/51735798356) · [在线验签记录](https://rekor.sigstore.dev/api/v1/log/entries?logIndex=4581284954)

## 观察结果

北京时间 2026 年 12 月 25 日 13:59–14:01，两端各执行 24 条非流式 Chat 请求。两端对应序号的请求体逐字节一致。47 条 HTTP 200，其中 4 条以工具调用结束，43 条正常停止；1 条 HTTP 400。没有 length 截断。每项、每个型号在每端只有一次观测。

| 观察项 | 原厂 M4 | SophNet M4 | 原厂 M3 | SophNet M3 |
| --- | ---: | ---: | ---: | ---: |
| D3 指定关闭思考 | HTTP 400 | HTTP 200 | HTTP 200 | HTTP 200 |
| D3 返回的思考 token | 无计量 | 50 | 0 | 51 |
| D0 默认 / D1 low / D2 max 的思考 token | 332 / 184 / 333 | 42 / 12 / 318 | 261 / 405 / 235 | 55 / 122 / 108 |
| 推理计数为正时有独立思考文本的次数 | 10/10 | 11/11 | 0/11 | 12/12 |
| P1、P2 请求输出概率 | 两次均无字段 | 两次均为 null | 两次均无字段 | 两次均为 null |
| T1 强制选择一个指定工具，名称和参数均正确 | 是 | 是 | 是 | 是 |
| J1 严格匹配单键 JSON 和数字 1 | 是 | 是 | 否 | 是 |

1. **思考开关有可复查的区别。** D3 的请求体均指定 `thinking.type=disabled`。相同型号、相同请求在两端的状态或计量不同。原厂 M4 错误分类保留为 other，不能从这份记录认定业务码就是 2013。原厂 M3 的 0 是返回的实际计数，区别于缺失值。
2. **默认档位值得进一步核实。** D0–D2 只变动推理档位。M4 显式 max 的两端计数较接近，省略设置或指定 low 的计数差距较大。各条件只有一次，不能从这些数字反推出具体生效档位。原厂文档注明 M3 不支持深度调节，不能把其自然波动解释成参数生效。
3. **概率和本轮分词测试未能区分 M3/M4。** 两边都未返回可用的输出概率。减去同端同型号的前缀基线后，两种重音输入和混合文本的净计数在四列均为 16、16、9。它们不能提供型号归属证据。
4. **不能把计数和字段位置混为一谈。** 原厂 M3 与 SophNet M3 本轮的推理独立字段展示方式不同。由于没有发布回答正文，无法确认原厂 M3 的正文里是否含有其他标记。J1 的否仅说明严格格式检查未通过，不代表完全不支持 JSON。
5. **仍有输入计量差异。** 同型号跨端可比的输入计量中，M4 有 10/11 一致，M3 有 8/12 一致。D0–D2 原厂两种型号均为 202，SophNet 分别为 202 和 215。T1 原厂两种型号均为 458，SophNet 分别为 463 和 458。模板或计量差异也可影响数字，不能据此认定实际运行的权重。

## 一次独立复核

在经审阅的本次发布版本根目录运行 `bash fingerprint-plan/verify-run.sh`。依赖 Python 3.11+、Bash、OpenSSL 3、GNU coreutils、tar 和支持 attestation 的 GitHub CLI。命令不调用模型，GitHub 验签可能需联网或登录。默认信任库路径为 `/etc/ssl/certs/ca-certificates.crt`，可用 CA_FILE 指定本机信任库。

- 先验证计划和代码清单的 DigiCert、Sectigo 回执，再验证结果清单的两份回执。计划时间为 13:55:20、13:55:21，结果时间为 14:02:31、14:02:34。OTS 仅作补充提交回执。
- 双端压缩包都必须通过同一份 Sigstore 证明，限定仓库、分支、工作流、GitHub 托管运行器及原采样提交。核对两个 subject、运行编号和 Rekor 记录 4581284954（14:01:09），再检查两份计划内容相等并重算逐项报告。
- 公开记录可证明归档及执行来源，不能单独认证服务端行为。实际路由、模板和推理参数处理仍需双方核实。

## 自行重复本轮

在独立仓库准备仅限 main 且需要人工审核的 minimax-live 和 sophnet-live。分别配置对应环境的 MINIMAX_API_KEY 与 SOPHNET_API_KEY，先运行 fingerprint.yml 的 offline 模拟。live 仅在确认计费预算和代码后手动执行。不使用真实凭据也可在本地运行 `python3 -B -m unittest discover -q`。新运行有自己的提交和运行编号，不能用上面绑定旧记录的验签命令冒充原批次。
