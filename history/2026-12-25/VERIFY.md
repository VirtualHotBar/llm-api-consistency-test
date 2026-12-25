# 独立校验

在本目录使用 Linux、OpenSSL 3 和系统标准信任库执行。信任根须来自验证者本机。命令可离线运行。

```sh
set -eu
ca=/etc/ssl/certs/ca-certificates.crt
sha256sum -c SHA256SUMS
for f in digicert sectigo; do
  openssl ts -verify -data SHA256SUMS -in "manifest-$f.tsr" -CAfile "$ca"
  openssl ts -reply -in "manifest-$f.tsr" -text | grep 'Time stamp:'
  openssl ts -verify -digest "$(cut -d' ' -f1 attachment.sha256)" -in "proofs/attachment-$f.tsr" -CAfile "$ca"
done
python3 check.py
```

先确认两家签名和摘要均通过，再将 SHA256SUMS 文件自身的哈希与独立保留的值核对。清单不递归包含自身或其签名。检查签发时间以及签发者，不能仅凭时间戳文件名判断。系统信任库路径依发行版而异。

可选的公开区块链证据可使用 OpenTimestamps 客户端独立检查。在副本上运行 `ots upgrade SHA256SUMS.ots` 及 `ots verify SHA256SUMS.ots`。仅 PendingAttestation 意味着尚无可核验的比特币区块确认。附件时间戳同理，需要与摘要匹配的原附件 PDF。
