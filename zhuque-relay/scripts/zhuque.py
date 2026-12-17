#!/usr/bin/env python3
"""朱雀中转 AI 检测的命令行客户端，只依赖 Python 标准库。

用法：
    zhuque.py text <文件路径|-> [--overall] [--raw] [--wait 秒]   检测文本，默认逐段标注
    zhuque.py image <图片 URL|本地文件> [--raw] [--wait 秒]        检测图片
    zhuque.py task <task_id> [--raw] [--wait 秒]                   查询任务，未出结果时继续等
    zhuque.py pricing                                             查询当前计价，不需要密钥

密钥从环境变量 ZHUQUE_API_KEY 读取。接口地址默认 https://matrix.wordflower.cn/v1，
可用环境变量 ZHUQUE_API_BASE 改写。

退出码：0 成功；1 请求出错，错误对象打印到标准错误；2 任务以 failed 结束。
常规失败服务端已自动退款；error_code 为 abandoned（已送检后超过 24 小时未取回）的弃单不退款。
取回时限与 apps/matrix/src/lib/content.ts 的 RETRIEVE_WINDOW_HOURS 对齐，矩阵测试会检查本文件。
"""
import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

API_BASE = os.environ.get("ZHUQUE_API_BASE", "https://matrix.wordflower.cn/v1").rstrip("/")
SITE_URL = "https://matrix.wordflower.cn"
MAX_TEXT_CHARS = 1000000
MAX_IMAGE_BYTES = 10 * 1024 * 1024
POLL_SECONDS = 1.0
REQUEST_TIMEOUT = 90
EXCERPT_CHARS = 40
MAX_REPORTED_SEGMENTS = 50
LABEL_TEXT = {"0": "人工", "1": "AI", "2": "疑似 AI"}

# 按 code 给模型的下一步提示：拿到错误对象就能决定是让用户配密钥、充值，还是等一等再试
HINTS = {
    "missing_api_key": "没有读到环境变量 ZHUQUE_API_KEY。请用户先到 {0} 注册并充值，"
                       "在用户中心「API 密钥」里创建一把密钥，再设成环境变量 ZHUQUE_API_KEY".format(SITE_URL),
    "invalid_api_key": "检查环境变量 ZHUQUE_API_KEY：应是以 sk-zq- 开头的完整密钥；拿不准就在用户中心禁用后重新创建",
    "insufficient_balance": "余额不足：请用户到 {0} 用户中心的「在线充值」里充值".format(SITE_URL),
    "rate_limited": "触发限流：等待 retry_after 秒后再试（服务端没给就等几秒）",
    "invalid_param": "内容为空或超出上限：文本最多 {0} 个字符，图片解码后不超过 10MB".format(MAX_TEXT_CHARS),
    "unreadable_input": "确认文件路径存在且可读：文本须是 UTF-8 编码的文件，图片可以是公网 URL 或本地 jpg / png / webp 文件",
    "bad_response": "服务端返回了意料之外的响应：稍后重试；持续出现就把 message 里的原文反馈给客服 " + SITE_URL,
    "network_error": "网络错误：稍后重试。重试同一段内容时复用原来的 Idempotency-Key，不会重复扣费",
}

# 网关或代理出错时响应体里没有 code，按状态码给提示
HINTS_BY_STATUS = {
    502: "网关或上游暂时不可用：稍后重试，重试同一段内容时复用原来的 Idempotency-Key",
    503: "服务暂时不可用：稍后重试",
    504: "网关超时：稍后重试，重试同一段内容时复用原来的 Idempotency-Key",
}


class ApiError(Exception):
    def __init__(self, error, retry_after=0):
        super().__init__(error.get("code") or error.get("message"))
        self.error = error
        self.retry_after = retry_after


def fail(error, retry_after=0):
    """请求层面的失败：错误对象与提示打到标准错误，退出码 1。服务端要求等待的秒数一并带出，提示里才指得到数"""
    payload = {"error": error, "hint": HINTS.get(error.get("code")) or HINTS_BY_STATUS.get(error.get("http_status"))}
    if retry_after:
        payload["retry_after"] = retry_after
    sys.stderr.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.exit(1)


def retry_after_seconds(headers):
    """Retry-After 按规范可以是秒数，也可以是 HTTP 日期。只认秒数，读不懂按 0 处理（随后至少等一个轮询间隔）"""
    try:
        return max(float(headers.get("Retry-After") or 0), 0.0)
    except ValueError:
        return 0.0


def call(method, path, body=None, idempotency_key=None):
    """发一次请求，返回信封里的 data。HTTP 错误、网络错误与畸形响应统一转成 ApiError"""
    headers = {"Accept": "application/json"}
    key = os.environ.get("ZHUQUE_API_KEY", "").strip()
    if key:
        headers["Authorization"] = "Bearer " + key
    if body is not None:
        headers["Content-Type"] = "application/json"
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(API_BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        body_text = error.read().decode("utf-8", "replace")
        try:
            detail = json.loads(body_text)
        except ValueError:
            detail = None
        if not isinstance(detail, dict):
            # 网关或代理回的 HTML、纯文本：留一段原文，免得只剩状态码无从排障
            detail = {"message": body_text[:200]}
        raise ApiError(dict(detail, http_status=error.code), retry_after_seconds(error.headers))
    except OSError as error:
        raise ApiError({"code": "network_error", "message": str(error)})
    # 解析失败不算网络错误：当成网络错误会让调用方按「稍后重试」盲目重发
    try:
        envelope = json.loads(raw)
    except ValueError as error:
        raise ApiError({"code": "bad_response", "message": "响应体不是合法 JSON：" + raw[:200]})
    if not isinstance(envelope, dict) or not isinstance(envelope.get("data"), dict):
        raise ApiError({"code": "bad_response", "message": "响应里没有 data：" + json.dumps(envelope, ensure_ascii=False)[:200]})
    return envelope["data"]


def require_key():
    if not os.environ.get("ZHUQUE_API_KEY", "").strip():
        fail({"code": "missing_api_key"})


def submit(path, payload):
    """提交任务。网络错误或限流时用同一个幂等键重试一次：服务端按「账号 + 键」去重，只受理一次、只扣一次费"""
    idempotency_key = str(uuid.uuid4())
    for attempt in (1, 2):
        try:
            return call("POST", path, payload, idempotency_key)
        except ApiError as error:
            transient = error.error.get("code") in ("network_error", "rate_limited")
            if attempt == 2 or not transient:
                raise
            time.sleep(max(error.retry_after, POLL_SECONDS))


def wait(task, limit):
    """轮询到终态。查询接口会在服务端就地推进任务，多数任务首次查询就出结果。
    每次查询之间至少隔一个轮询间隔；服务端通过 Retry-After 要求等更久时照做，但不越过 limit（--wait 的秒数）。
    到了时限仍是中间态就原样返回，调用方可以稍后用 task 子命令补查"""
    deadline = time.monotonic() + limit
    while task.get("status") in ("pending", "running") and time.monotonic() < deadline:
        time.sleep(POLL_SECONDS)
        path = "/tasks/" + urllib.parse.quote(str(task.get("task_id") or ""), safe="")
        try:
            task = call("GET", path)
        except ApiError as error:
            transient = error.error.get("code") in ("network_error", "rate_limited") \
                or error.error.get("http_status") in (500, 502, 503, 504)
            if not transient:
                raise
            time.sleep(min(error.retry_after, max(deadline - time.monotonic(), 0)))
    return task


def flagged_row(segment, text):
    """被判为 AI / 疑似 AI 的一段。position 按 Unicode 码点计，是 [起始位置, 段长]；
    手里有原文（刚提交的文本）就按位置截 excerpt，没有（task 子命令补查）就用响应里自带的段文本"""
    label = str(segment.get("label"))
    row = {"label": segment.get("label"), "label_text": LABEL_TEXT.get(label, label), "conf": segment.get("conf")}
    position = segment.get("position")
    # position 由上游透传，形状不对就只报标签与置信度，不为一段坏数据丢掉整个结果
    well_formed = isinstance(position, (list, tuple)) and len(position) == 2 \
        and all(isinstance(value, int) and not isinstance(value, bool) for value in position)
    start, length = position if well_formed else (None, 0)
    if start is not None:
        row["position"] = [start, length]
    if text is not None and start is not None:
        row["excerpt"] = text[start:start + min(length, EXCERPT_CHARS)]
    elif segment.get("text"):
        row["excerpt"] = segment["text"][:EXCERPT_CHARS]
    return row


def compact(task, text=None):
    """给模型看的精简结果：不带逐段原文，只留整体置信度与被判为 AI / 疑似 AI 的段落位置。要完整响应用 --raw"""
    result = task.get("result") or {}
    out = {name: task.get(name) for name in
           ("task_id", "provider", "status", "error_code", "error_msg", "cost", "latency_ms")}
    if task.get("status") == "succeeded":
        if task.get("provider") == "zhuque-image":
            out["confidence"] = (result.get("data") or {}).get("confidence")
        else:
            for name in ("softmax_confidence", "ratio_confidence", "labels_ratio", "text_parts", "partial", "succeeded_parts", "failed_parts"):
                if name in result:
                    out[name] = result[name]
            segments = result.get("segment_labels") or []
            flagged = [segment for segment in segments if str(segment.get("label")) in ("1", "2")]
            out["chars"] = len(text) if text is not None else None
            out["segments_total"] = len(segments)
            out["flagged_total"] = len(flagged)
            out["flagged"] = [flagged_row(segment, text) for segment in flagged[:MAX_REPORTED_SEGMENTS]]
            out["flagged_truncated"] = len(flagged) > MAX_REPORTED_SEGMENTS
    return {name: value for name, value in out.items() if value is not None}


def read_text(path):
    try:
        # stdin 走 buffer：Windows 下 sys.stdin 的默认编码不一定是 UTF-8
        raw = sys.stdin.buffer.read().decode("utf-8") if path == "-" else open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as error:
        fail({"code": "unreadable_input", "message": str(error)})
    text = raw.strip()
    if not text:
        fail({"code": "invalid_param", "message": "文件里没有内容"})
    if len(text) > MAX_TEXT_CHARS:
        fail({"code": "invalid_param", "message": "文本有 {} 个字符，超过上限 {} 个，请拆分后分次检测".format(len(text), MAX_TEXT_CHARS)})
    return text


def image_payload(source):
    """图片检测的请求体：公网 URL 原样给 image_url，本地文件转成 Base64"""
    if source.startswith(("http://", "https://")):
        return {"image_url": source}
    try:
        with open(source, "rb") as handle:
            content = handle.read()
    except OSError as error:
        fail({"code": "unreadable_input", "message": str(error)})
    if len(content) > MAX_IMAGE_BYTES:
        fail({"code": "invalid_param", "message": "图片有 {} 字节，超过 10MB 上限".format(len(content))})
    return {"image_base64": base64.b64encode(content).decode("ascii")}


def run_text(args):
    text = read_text(args.path)
    task = submit("/text/classify", {"text": text, "is_merge": True if args.overall else False})
    return wait(task, args.wait), None if args.overall else text


def run_image(args):
    return wait(submit("/image/classify", image_payload(args.source)), args.wait), None


def run_task(args):
    return wait(call("GET", "/tasks/" + urllib.parse.quote(args.task_id, safe="")), args.wait), None


def main():
    parser = argparse.ArgumentParser(description="朱雀中转 AI 检测客户端")
    commands = parser.add_subparsers(dest="command", required=True)

    def add_common(sub):
        sub.add_argument("--raw", action="store_true", help="输出完整任务对象，不做精简")
        sub.add_argument("--wait", type=float, default=300.0, help="等待结果的最长秒数，默认 300")

    text = commands.add_parser("text", help="检测文本，路径为 - 时从标准输入读")
    text.add_argument("path")
    text.add_argument("--overall", action="store_true", help="只要整体判定，不逐段标注")
    add_common(text)
    image = commands.add_parser("image", help="检测图片，公网 URL 或本地文件")
    image.add_argument("source")
    add_common(image)
    task = commands.add_parser("task", help="查询任务，未出结果时继续等")
    task.add_argument("task_id")
    add_common(task)
    commands.add_parser("pricing", help="查询当前计价，不需要密钥")

    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    if args.command == "pricing":
        output = call("GET", "/pricing")
    else:
        require_key()
        task, text = {"text": run_text, "image": run_image, "task": run_task}[args.command](args)
        output = task if args.raw else compact(task, text)
        if task.get("status") == "failed":
            sys.stdout.write(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
            sys.exit(2)
    sys.stdout.write(json.dumps(output, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    try:
        main()
    except ApiError as error:
        fail(error.error, error.retry_after)
