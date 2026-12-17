---
name: zhuque-relay
description: 用腾讯朱雀检测模型检测文本、文章、论文或图片是否由 AI 生成（AIGC 检测、AI 率检测、AI 生成内容识别），通过按量计费的第三方中转服务「朱雀中转」调用。只要用户想知道某段文字、某个文件、某张图是不是 AI 写的或 AI 画的，提到 AI 率、AIGC 检测、疑似 AI、AI 含量、查 AI，或用英文说 AI detection、AIGC detection、AI-generated check，即使用户没有点名朱雀也要用。需要用户自己的 API Key，没有时按本技能的指引帮用户获取并配置。
---

# 朱雀 AI 检测

通过朱雀中转的 HTTP 接口判断文本或图片是否由 AI 生成。动手前先记住两件事，后面每一步都由它们决定：**密钥只能由用户提供**，以及**每次成功提交都会花用户的钱**。

## 先确认密钥

本技能不带任何密钥，也不要替用户编一个。

1. 读环境变量 `ZHUQUE_API_KEY`（`sk-zq-` 开头）。
2. 读不到：把下面「怎么拿密钥」原样发给用户，让用户自己设到环境变量或客户端的密钥配置里，设好后让用户回一句再继续。能在客户端的密钥管理里配就不要让密钥出现在对话里。
3. 请求返回 401：密钥缺失、写错或已被禁用，回到第 2 步。

**怎么拿密钥**（可以直接复制给用户）：

> 1. 打开 https://matrix.wordflower.cn ，点右上角「登录 / 注册」，用邮箱验证码注册。
> 2. 进入用户中心，在「在线充值」里用微信或支付宝充值。文本检测每 1000 字 0.16 元、每次最低 0.16 元；图片检测每张 0.12 元；按累计净实付自动等级打折（8 折—5 折）。
> 3. 在「API 密钥」里点「创建密钥」。密钥只完整显示一次，请马上保存。
> 4. 把密钥设成环境变量 `ZHUQUE_API_KEY`：macOS / Linux 在 `~/.zshrc` 里加一行 `export ZHUQUE_API_KEY=sk-zq-...`；Windows 在 PowerShell 里执行 `setx ZHUQUE_API_KEY sk-zq-...`。重新打开终端或客户端后生效。

不要把密钥写进代码、文件、提交记录或日志。回复里需要提到密钥时只说前 6 位。

## 怎么调用

按顺序选第一种可用的：

1. **客户端已配置朱雀中转的 MCP 连接**（能看到工具 `detect_text`、`detect_image`、`get_task`、`get_pricing`）：直接调工具。`detect_text` 与 `detect_image` 没等到结果时返回 `pending` / `running` 的任务视图与 `task_id`，用 `get_task` 继续查，不要重新提交。
2. **否则用自带脚本**（Python 3，只用标准库）：

   ```bash
   python3 scripts/zhuque.py text <文件路径>              # 文本，默认逐段标注；路径写 - 表示读标准输入
   python3 scripts/zhuque.py image <图片URL或本地文件>    # 图片，jpg / png / webp，解码后不超过 10MB
   python3 scripts/zhuque.py task <task_id>              # 补查之前没出结果的任务
   python3 scripts/zhuque.py pricing                     # 当前价格，不收费、不需要密钥
   ```

   脚本自己带幂等键、自动等到结果，成功时向标准输出打印一个 JSON 对象。默认是精简结果（不带逐段原文），要完整响应加 `--raw`；只要整体判定不要逐段标注加 `--overall`。
3. **脚本跑不了**（没有 Python）：用 cURL 直接调 REST 接口，字段说明见 https://matrix.wordflower.cn/docs.md 。要点：请求头 `Authorization: Bearer $ZHUQUE_API_KEY`；提交类请求另带 `Idempotency-Key`（一个 UUID）；提交后每隔 1 秒以上查一次 `GET /v1/tasks/{task_id}`，直到 `status` 是 `succeeded` 或 `failed`。

用户给的是 docx、PDF 这类文件时，先转成 UTF-8 纯文本再送检。

## 花钱前先确认

文本每 1000 字 0.16 元（不足 1000 字按 1000 字算），图片每张 0.12 元，提交即扣费。账户按累计净实付自动等级打折（满 2,000 元 8 折至满 100,000 元 5 折），实扣以折后为准；给用户估价时按原价估即可，实扣只会更低。

- 用户明确要求检测、内容也是用户给的：直接做。
- 批量（多个文件、整个目录）或预计费用超过 1 元：先告诉用户条数与大概费用，等用户同意。
- 内容里有个人隐私或未公开的商业信息：先提醒一句——送检内容会传输给上游检测服务商。

## 幂等与重试

每次新提交都带一个新的 `Idempotency-Key`。同一个键重复提交只执行一次、只扣一次费，所以：

- 网络超时后重试：复用上一次的键。
- 改了内容：换新键。服务端只按「账号 + 键」去重，不比对内容，复用旧键拿回的是上一次的结果。

脚本已经照此处理。

## 读结果

脚本默认输出的文本结果长这样：

```json
{
  "status": "succeeded",
  "cost": "1.9200",
  "softmax_confidence": 0.9987,
  "ratio_confidence": 0.9821,
  "labels_ratio": { "0": 0.35, "1": 0.65 },
  "chars": 12000,
  "segments_total": 96,
  "flagged_total": 61,
  "flagged": [
    { "label": 1, "label_text": "AI", "conf": 0.9976, "position": [210, 138], "excerpt": "后半段由模型生成的续写" }
  ],
  "flagged_truncated": false
}
```

- `softmax_confidence`、`ratio_confidence`：整体 AI 置信度的两个口径，越接近 1 越可能由 AI 生成。
- `labels_ratio`：各标签占比，`"0"` 人工、`"1"` AI、`"2"` 疑似 AI。
- `flagged`：被判为 AI 或疑似 AI 的段落。`position` 是 `[起始位置, 段长]`，按 Unicode 码点从 0 计，`excerpt` 是该段开头。超过 50 段时只列前 50 段，`flagged_truncated` 为 `true`，总数看 `flagged_total`。
- 图片检测只有一个 `confidence`：图片为 AI 生成的置信度。
- `cost`：本次扣费金额（元）。

向用户汇报时写清三样：整体判断与置信度、哪些位置被判为 AI（需要引用原文时按 `position` 回原文截取）、一句免责说明。逐段的切法由上游决定，不按段落或句子对齐，别把它说成「第几段」。

## 出错时

<!-- 查询/取回时限与 apps/matrix/src/lib/content.ts 的 QUERY_WINDOW_MINUTES / RETRIEVE_WINDOW_HOURS 对齐，矩阵测试会检查本文件。 -->
| 现象 | 含义 | 怎么做 |
| --- | --- | --- |
| 脚本提示 `missing_api_key` / HTTP 401 | 没有密钥或密钥无效 | 回到「先确认密钥」 |
| HTTP 402 | 余额不足 | 请用户到用户中心充值，不要反复重试 |
| HTTP 429 | 触发限流 | 等响应头 `Retry-After` 指定的秒数再试，复用原幂等键 |
| HTTP 400 | 内容为空，或文本超过 100 万字符 | 告诉用户；超长的拆开分次检测 |
| `status` 为 `failed` | 检测失败，服务端已自动退款 | 换新键重试一次；仍失败就把 `error_code` 告诉用户 |
| `status` 为 `failed` 且 `error_code` 为 `abandoned` | 已送检后超过 24 小时没取回结果，不退款 | 把 `task_id` 与 `error_code` 告诉用户，由用户决定是否重新提交 |
| `error_code` 为 `partial_failed` | 长文部分分片失败 | 结果可用，失败分片已退差额，汇报时说明 |
| 一直是 `pending` / `running` | 还没出结果 | 用 `task` 子命令补查。提交后 30 分钟内没有被查询的任务会被关闭并全额退款 |

## 关于这项服务

朱雀中转由南昌市敏兜科技有限公司（妙笔生花）提供，是独立的第三方中转接口，底层接入腾讯朱雀检测模型，非腾讯官方产品。检测结果是概率性判断，仅供参考，不能作为学术、法律、招聘或内容审核等决策的唯一依据。接口的完整说明见 https://matrix.wordflower.cn/docs 。
