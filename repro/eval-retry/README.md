# DeepSpec 转换失败与重试

[下载离线复现包](deepspec-retry-repro-005e03b.zip?raw=true) · [核对 SHA-256](SHA256SUMS) · [源码和英文说明](kit/) · [逐步结果](results.json)

这是个人 fork 中的验证记录，基于 [005e03b](https://github.com/deepseek-ai/DeepSpec/tree/005e03b81cec38b7da6399833d609ee89a2587f2)。两项提案各自解决一个问题。第二个分片损坏时，若只要第一行，[#100](https://github.com/deepseek-ai/DeepSpec/pull/100) 读够就停。若确实需要第二行，[#101](https://github.com/deepseek-ai/DeepSpec/pull/101) 会在转换失败后尝试清理本次创建的输出，修复输入后可以在原路径从头重跑。

## 复现

解压到独立、可写的目录，在该目录用 Python 3.10 或更高版本运行。已有分支副本时可以直接进入 [kit](kit/) 执行同一命令。仅使用标准库。

```sh
python -I -B -S -X utf8 reproduce.py
```

结束时的 `PASS` 表示各版本符合各自的预期，包括原版应当失败的测试。末行给出本次运行的 `summary.json`。程序为每次运行建立新目录，不动先前记录。下载函数由本地文件替代，JSONL 解析、格式化、参数解析和写入使用转换器源码。

| 版本 | 同一组回归测试 | 只取首行，第二分片损坏 | 需要第二行，修复后原路径重试 |
| --- | ---: | --- | --- |
| 原版 | 1/5 | 读取第二分片时报错 | 被已有文件拦住 |
| 只加 #100 | 3/5 | 完成一行 | 被已有文件拦住 |
| 只加 #101 | 3/5 | 读取第二分片时报错 | 成功 |
| 两项合用 | 5/5 | 完成一行 | 成功 |

## 复核结果

2026 年 12 月 21 日在 Windows Python 3.12.4 和 Linux Python 3.10.12 分别解包执行。每个平台覆盖 4 个版本各 10 个场景。110 次 `main()` 调用逐步比较报错类别、分片请求顺序、输出是否存在和行数，结果一致。每端对 96 次存在文件的状态按本机换行符独立核对内容，另有 14 次预期无文件。

数据为六个合成分片，每个含一个两轮用户提问。测试包括第二分片的 JSON 损坏和读取中断、达到行数上限、合法与非法分割参数、修复后重试及重复写入保护。分片之间会产生不同的调用次数，不能把次数当作独立样本。

这两份固定版本的 GitHub 补丁上下文有重叠。LF 和 CRLF 下两个合并顺序均已实测。普通 `git apply` 叠加时失败，保留基线对象的三方应用、合并和挑取提交得到相同内容。合并版仅用于本地验证。

清理失败输出会丢弃已写入的前几行。强制结束、断电、文件被占用或并发改名时仍可能留下文件，写入也不会对读者原子可见。未下载真实数据，未执行训练或推理。原始许可证和声明见 [LICENSE](kit/LICENSE) 和 [NOTICE](kit/NOTICE)。代码、测试及文档有 AI 协助。

## Quick reproduction

Download the small archive above or use [kit](kit/). Run the command in that directory. The [test notes](kit/README.md) describe both proposals, expected failures and limitations. The bundled snapshots are for reproducing the two proposed changes. The merged snapshot is a local comparison only.
