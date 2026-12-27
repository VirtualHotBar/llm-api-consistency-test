# 第二次实验事先说明

[首阶段运行](https://github.com/VirtualHotBar/llm-api-consistency-test/actions/runs/52120262548) 未达到[原计划](https://github.com/VirtualHotBar/llm-api-consistency-test/blob/0527d0e480f817facb166d030e03f4212d4194a3/benchmark/README.md)的继续条件。原厂 32 条完整，SophNet 第 23 条为 transport，耗时 120193 ms，无 HTTP 状态。平台两型号各 11 条有效，低于每路 12 条。工作流最终标记失败，签名仍可验证。原实验到此停止。保留该部分样本，原始计划和失败结果不作修改。

## 与原方案的偏离

在得知上述缺失、用量和时延后另行登记独立测试。仅采用首轮未发送过的 extension.json，SHA-256 为 3d26d3434eb72fb0dfec40ed5761e9da284c86e7563a4197ec63c6a21d7ccdf8。题目、顺序、参数、计分、四路选择对照规则沿用第一次采样前的版本。客户端超时从 120 秒放宽到 300 秒，服务端请求体无改动。仅放行工作流序号 3 的首次尝试，每端最多 64 次，禁止重试。两次实验合计最多 183 次请求尝试。若再次中断，保留部分结果并停止，不追加采集。

## 判分范围

24 道 MMLU-Pro 子集题独立报告，不与第一批合成 32 题完整评测。8 道偏好题只提供换位版选择，无法单独判定稳定性。如比较首批已完成的对应原版，必须另列为跨批探索，按原规则还原语义，任一缺失不投票。样本不足时报告证据不足。输入量差异是额外观察，不用于判定模型身份。

完整批次可用下列命令复算，缺失时单列部分结果。

```sh
python3 benchmark_score.py --independent --mode live extension-dir
```
