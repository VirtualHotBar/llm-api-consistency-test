# 本地历史材料的时间证明

原始历史归档保留了首次提交的 .ots 文件，本目录另存升级后的证明，没有修改原文件。这里的两份证明只覆盖本地批次的 SHA256SUMS 清单和备好的 PDF 摘要，不包括后来的 Actions 运行。

| 证明 | 对应原件或摘要 |
| --- | --- |
| [SHA256SUMS.ots](SHA256SUMS.ots) | [历史清单](../../../history/2026-12-25/SHA256SUMS) |
| [attachment.pdf.ots](attachment.pdf.ots) | [PDF 摘要](../../../history/2026-12-25/attachment.sha256)，PDF 未公开 |

两份证明的 BitcoinBlockHeaderAttestation 都在高度 **981511**。区块头时间为 2026-12-25 04:12:59 UTC，复核时区块高度 981516，含所在区块累计 6 次确认。区块时间来自矿工填写的区块头，不是精确的请求、采集、邮件发送或签收时刻。其他日历还可显示 pending。

- [Blockstream](https://blockstream.info/block/00000000000000000000db07d3519f3108e4b05724e3ec4e27255e16f16cc4c0)
- [mempool.space](https://mempool.space/block/00000000000000000000db07d3519f3108e4b05724e3ec4e27255e16f16cc4c0)

## 复核方法

建议用已同步的 Bitcoin Core 和 [OpenTimestamps](https://github.com/opentimestamps/opentimestamps-client) 独立验证。在仓库根目录执行以下命令。

```sh
d=review/2026-12-25/bitcoin
old=history/2026-12-25
ots verify -f "$old/SHA256SUMS" "$d/SHA256SUMS.ots"
ots verify -d "$(cut -d' ' -f1 "$old/attachment.sha256")" "$d/attachment.pdf.ots"
```

本次使用另一种核对方式。使用 opentimestamps 0.5.0 和 python-bitcoinlib 0.12.2 读取证明，向上述两个来源查询区块高度、区块标识和区块头，对比来源后在本地校验文件与区块头的关系。结果保存在 [清单复核记录](final-manifest.json) 和 [PDF 复核记录](final-pdf.json)。该方法依赖公开服务报告的区块头，不等于自行运行全节点验证共识。以下命令验证公开清单，只向区块浏览器传输公开查询参数。

```sh
python3 review/2026-12-25/bitcoin/verify_header.py review/2026-12-25/bitcoin/SHA256SUMS.ots history/2026-12-25/SHA256SUMS
```
