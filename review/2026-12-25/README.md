# 两批 36 条调用的独立核对

[逐题复算](RESULTS.md) · [平台和原厂资料](SOURCES.md) · [本地批次](../../history/2026-12-25/) · [Actions 实测](https://github.com/VirtualHotBar/llm-api-consistency-test/actions/runs/51725068519) · [公开透明日志](https://rekor.sigstore.dev/api/v1/log/entries?logIndex=4581137662)

四个请求体在两批中逐字节相同。只有 6 条明确请求了概率，均记录为 null，回答摘要都与固定的 JSON 答案相符。开放题 D3 的思考 token 中位数在本地为 52，在 Actions 为 876。不能假设所有题都稳定偏短。计量摘要不构成底层模型身份证明。

## 一条命令复核

在审核过的仓库根目录运行 `bash review/2026-12-25/verify.sh`。要求 Bash、Python 3.11+、OpenSSL 3、GNU coreutils 和支持 attestation 的 GitHub CLI。CA 文件可用 CA_FILE 指向本机信任库。GitHub 验签可能要求联网或登录。不会发送模型请求。

脚本校验两家时间戳机构、先前本地摘要、计划与首轮在线采样的绑定，逐字重算报告，检查归档内容，并验证 GitHub 托管运行器签名、固定提交、分支及工作流身份。签名文件和透明日志条目均随仓库存档，避免仅依赖易过期的执行页面。[本地清单和 PDF 的区块时间证明](bitcoin/)另行验证。首次 GitHub 实测的 OTS 回执单独存档，未将它计作已确认。

旧档案只公开了脱敏摘要。回答及思考正文未发布，不能仅凭哈希验证原始输出内容。时间戳和签名不是模型供应商的服务端证明。
