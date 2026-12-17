# zhuque-relay-skill

让 AI 助手自己调用[朱雀 AI 检测](https://matrix.wordflower.cn)的 Agent Skill。

你只需要配置一把 API Key。剩下的——提交检测、等待结果、解释结论——都由 agent 完成。

- **检测什么**：文本（文章、论文、稿件）是否由 AI 生成，可以逐段标注；图片是否为 AI 生成。
- **底层是什么**：腾讯朱雀检测模型，通过「朱雀中转」的 HTTP 接口调用。按量计费：文本每 1000 字 0.16 元起，图片每张 0.12 元起；按累计净实付自动等级打折（8 折—5 折），实扣以等级折扣计。
- **给谁用**：Claude Code、Cursor、ZCode 等支持 Agent Skills 或 MCP 的 AI 助手。

> 朱雀中转是独立第三方服务，非腾讯官方产品。检测结果是概率性判断，仅供参考。

## 快速开始

### 1. 获取 API Key

1. 打开 <https://matrix.wordflower.cn>，点右上角「登录 / 注册」，用邮箱验证码注册。
2. 进入用户中心，在「在线充值」里用微信或支付宝充值。
3. 在「API 密钥」里点「创建密钥」。密钥以 `sk-zq-` 开头，**只完整显示一次**，请马上保存。

### 2. 配置密钥

把密钥设成环境变量 `ZHUQUE_API_KEY`：

```bash
# macOS / Linux：写进 ~/.zshrc，然后重新打开终端
export ZHUQUE_API_KEY=sk-zq-你的密钥
```

```powershell
# Windows：在 PowerShell 里执行，然后重新打开终端或客户端
setx ZHUQUE_API_KEY sk-zq-你的密钥
```

客户端有密钥管理功能的，设在那里也可以。不要把密钥写进代码、文件或提交记录。

### 3. 安装到你的 AI 助手

技能就是一个 `zhuque-relay/` 目录，放进 AI 助手的技能目录即可：

| 客户端 | 技能目录 |
| --- | --- |
| Cursor、Codex，以及遵循 [agentskills.io](https://agentskills.io) 约定的客户端 | `~/.agents/skills/zhuque-relay/` |
| Claude Code | `~/.claude/skills/zhuque-relay/` |

```bash
git clone https://github.com/Project-Nine-Studio/zhuque-relay-skill.git /tmp/zhuque-relay-skill
mkdir -p ~/.agents/skills && cp -r /tmp/zhuque-relay-skill/zhuque-relay ~/.agents/skills/
```

用 Claude Code 的话，把上面的 `~/.agents/skills` 换成 `~/.claude/skills`。

- 只想在某个项目里用：把 `zhuque-relay/` 放进项目的 `.agents/skills/`（Cursor、Codex 等）或 `.claude/skills/`（Claude Code）。
- 没装 Git：`zhuque-relay/` 里的 `SKILL.md` 与 `scripts/zhuque.py` 两个文件就是技能的全部，按上表的位置放好即可。
- 国内访问 GitHub 不稳定：同样的文件也放在服务站点上——[SKILL.md](https://matrix.wordflower.cn/skills/zhuque-relay/SKILL.md)、[scripts/zhuque.py](https://matrix.wordflower.cn/skills/zhuque-relay/scripts/zhuque.py)。

## 用法

装好并配好密钥后，在对话里直接说：

- 「检测一下 `draft.md` 的 AI 率」
- 「这篇论文哪些段落像 AI 写的？」
- 「这张图 <https://example.com/a.png> 是不是 AI 生成的？」
- 「把 `chapters/` 目录下的文件都查一遍 AI 率」——批量检测前，agent 会先报条数和大概费用，等你同意再提交。

还没有密钥时，agent 会引导你走完注册、充值、创建密钥这几步，然后等你说「配好了」再继续。它不会编造密钥，也不会把密钥写进代码。

## 工作方式

```text
zhuque-relay/
├── SKILL.md            触发条件与工作流程
└── scripts/
    └── zhuque.py       命令行客户端，只依赖 Python 标准库
```

`SKILL.md` 规定了五步：确认密钥 → 选调用方式（MCP 连接，或自带脚本，或 cURL）→ 花钱前确认 → 读结果 → 出错处理。

`scripts/zhuque.py` 是 agent 实际调用的客户端：

| 命令 | 作用 |
| --- | --- |
| `zhuque.py text <文件路径>` | 检测文本，默认逐段标注；路径写 `-` 表示读标准输入 |
| `zhuque.py image <图片 URL 或本地文件>` | 检测图片，支持 jpg / png / webp |
| `zhuque.py task <task_id>` | 补查之前没出结果的任务 |
| `zhuque.py pricing` | 查询当前计价，不需要密钥 |

- 密钥从环境变量 `ZHUQUE_API_KEY` 读取；接口地址可用 `ZHUQUE_API_BASE` 改写。
- 每次提交自动带幂等键，网络超时重试不会重复扣费；提交后自动等到结果。
- 默认输出精简的 JSON（整体置信度、各标签占比、被判为 AI 的段落位置），不把逐段原文灌进上下文。要完整响应加 `--raw`。
- 退出码：`0` 成功，`1` 请求出错（错误对象与下一步提示打印到标准错误），`2` 任务以失败结束（常规失败服务端已自动退款）。

## 改用 MCP

不想装技能、只想让 AI 助手在对话里直接调用检测，可以改用朱雀中转的 MCP 端点：

```json
{
  "mcpServers": {
    "zhuque-relay": {
      "type": "http",
      "url": "https://matrix.wordflower.cn/mcp",
      "headers": { "Authorization": "Bearer sk-zq-你的密钥" }
    }
  }
}
```

两种方式共用同一个 API Key 与同一份余额，文本和图片都能检测。

## 计费

| 检测类型 | 价格（原价） | 最低收费 |
| --- | --- | --- |
| AI 文本检测 | 0.16 元 / 1000 字 | 0.16 元 / 次 |
| AI 图片检测 | 0.12 元 / 张 | 0.12 元 / 次 |

- 提交即扣费。请求没有被受理（参数不合法、限流、余额不足）不扣费；检测失败自动退款。
- 字符数按 Unicode 字符计，费用按计价单位向上取整。
- **等级折扣**：按累计净实付（充值成功金额 − 已批准退款）实时分级——满 2,000 元 8 折、满 10,000 元 7 折、满 50,000 元 6 折、满 100,000 元 5 折，可升可降；实扣 = round(原价费用 × 折扣)，任务行 `discount_bp` 标注本单折扣（10000 = 无折扣）。
- 实时价格与阶梯以 `GET https://matrix.wordflower.cn/v1/pricing` 为准（`tiers` 字段返回当前生效的等级阶梯）。

## 隐私

送检内容会传输给上游检测服务商。朱雀中转只在任务送达上游之前保存送检内容，提交给上游后即清除；长期保留的只有检测结果、字数与计费记录。

## 常见问题

<dl>
  <dt>agent 说没有密钥，或者报 401</dt>
  <dd>确认环境变量 <code>ZHUQUE_API_KEY</code> 是以 <code>sk-zq-</code> 开头的完整密钥，并且设置之后重新打开过终端或客户端。</dd>
  <dt>报 402</dt>
  <dd>余额不足，到用户中心「在线充值」。</dd>
  <dt>报 429</dt>
  <dd>触发限流（提交每秒 20 次、查询每秒 60 次），稍等再试。</dd>
  <dt>密钥泄露了怎么办</dt>
  <dd>到用户中心「API 密钥」禁用这把密钥，再创建一把新的。</dd>
  <dt>支持哪些文件格式</dt>
  <dd>文本需是 UTF-8 纯文本，docx、PDF 先转成文本；图片支持 jpg、png、webp。</dd>
</dl>

接口的完整说明见[接口文档](https://matrix.wordflower.cn/docs)。

## 许可证

[MIT](LICENSE)
