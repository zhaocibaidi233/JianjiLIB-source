# -*- coding: utf-8 -*-
"""把底层异常/英文系统报错翻译成用户可读的中文提示。

用户界面（后台任务错误明细、导入失败提示）不应该直接展示 `[Errno 2] No such
file or directory: 'C:\\...'` 这类 Python/操作系统原文。这里做统一兜底：

- 能识别的常见异常（文件缺失/权限/磁盘满/Excel 文件损坏/编码/超时/数据库连接等）
  映射成明确的中文原因与处理建议；
- 已经是中文的业务错误文本原样保留（避免改写各模块精心写的提示）；
- 未识别的英文底层异常收敛成安全的中文兜底，真正的异常堆栈仍留在服务日志。
"""
from __future__ import annotations

import errno
import re
from typing import Any

_CJK_RE = re.compile(r"[\u3400-\u9fff]")


def has_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text or ""))


def friendly_error(error: Any) -> str:
    """返回最多 800 字的中文错误提示；原始异常请由调用方写日志。"""
    if isinstance(error, BaseException):
        raw = str(error).strip()
        name = type(error).__name__.lower()
        err_no = getattr(error, "errno", None)
    else:
        raw = str(error or "").strip()
        name = ""
        err_no = None
    if not raw:
        return "处理失败，请稍后重试。"
    if has_cjk(raw):
        return raw[:800]

    low = raw.lower()

    # ---- 文件系统 ----
    if ".job-data" in low or re.search(r"(?:^|[\\\\/])\d+\.bin(?:['\"]?$)", low):
        return "上传的导入文件已丢失或已被系统清理，请重新选择原文件再导入。"
    if (err_no == errno.ENOENT or "filenotfounderror" in name
            or "no such file or directory" in low):
        return "找不到所需的文件，请确认文件未被移动或删除后再试。"
    if (err_no in (errno.EACCES, errno.EPERM) or "permissionerror" in name
            or "permission denied" in low or "access is denied" in low):
        return "没有读写文件的权限，请检查文件是否被其他程序占用，或目录权限是否足够。"
    if err_no == errno.ENOSPC or "no space left on device" in low:
        return "磁盘空间不足，无法保存上传文件，请清理磁盘空间后重试。"
    if err_no == errno.ENAMETOOLONG or "file name too long" in low:
        return "文件名或路径过长，请缩短文件名后重试。"
    if "is a directory" in low or "isadirectoryerror" in name:
        return "文件路径异常：需要文件却指向了文件夹，请重新选择文件。"
    if "not a directory" in low or "notadirectoryerror" in name:
        return "文件路径异常：目录不存在或不是文件夹，请重新选择文件。"

    # ---- 文件格式 / 编码 ----
    if ("badzipfile" in name or "file is not a zip file" in low
            or "not a zip file" in low or "bad magic number for file header" in low):
        return "文件已损坏或不是有效的 Excel（.xlsx）文件，请用 Excel 重新保存后上传。"
    if ("invalidfileexception" in name or "invalid file format" in low
            or "openpyxl does not support" in low or "unsupported file format" in low):
        return "文件格式不受支持，请上传 .xlsx 格式的 Excel 文件。"
    if ("unicodedecodeerror" in name or "codec can't decode" in low
            or "invalid start byte" in low or "invalid continuation byte" in low):
        return "文件编码无法识别，请将文件另存为 UTF-8 编码后重试。"
    if "unicodeencodeerror" in name:
        return "文件包含无法处理的字符，请检查文字编码或特殊符号后重试。"
    if ("jsondecodeerror" in name or "expecting value" in low
            or "expecting property name" in low):
        return "文件内容格式不正确，无法解析，请检查文件后重试。"

    # ---- 数据内容 ----
    if "indexerror" in name or "list index out of range" in low:
        return "文件内容不完整，缺少必要的列或行，请检查表格后重试。"
    if "keyerror" in name:
        return "文件缺少必要的字段或列，请检查表头与列映射后重试。"
    if "duplicate key value violates unique constraint" in low:
        return "数据已存在，请勿重复提交相同内容。"
    if "invalid input syntax for type" in low or "could not convert string to float" in low:
        return "输入的数据格式不正确，请检查表格中的数字/日期列。"
    if "value too long for type" in low or "stringdatatruncation" in name:
        return "某列内容超过允许长度，请缩短后重试。"

    # ---- 资源 / 连接 / 数据库 ----
    if "memoryerror" in name or "out of memory" in low:
        return "文件过大导致内存不足，请拆分文件后重试。"
    if ("timeout" in name or "timed out" in low or "timeouterror" in low
            or "timeout expired" in low):
        return "处理超时，请稍后重试；文件较大时可拆分后再导入。"
    if ("connectionerror" in name or "could not connect" in low
            or "connection refused" in low or "connection reset" in low
            or "server closed the connection" in low or "operationalerror" in name):
        return "数据库或依赖服务连接异常，请稍后重试；如持续出现请联系管理员。"
    if "deadlock detected" in low or "database is locked" in low:
        return "数据库繁忙，请稍后重试。"

    # ---- 其它英文异常统一收口；原始堆栈保留在服务日志里 ----
    return "处理失败，请稍后重试；如问题持续出现，请联系管理员查看运行日志。"
