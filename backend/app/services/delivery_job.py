# -*- coding: utf-8 -*-
"""后台任务：发货清单 Excel 导入（`POST /jobs/import-delivery-excel`）。

与 ISO 后台任务（`services/batch.py::run_iso_import_job`）同口径：

- 任务行 `jobs.type = "import-delivery-excel"`，进度经 `GET /jobs/{id}` 轮询；
- 每 500 行（图书库）/ 200 行（资源库）一个检查点：提交本块、刷新 `locked_at`
  心跳、写 `progress/message/result`；收到取消信号在下一检查点抛 `JobCancelled`，
  已提交的分块保留，任务落 `cancelled`；
- 新建的图书库若最终 0 条入库，回收空库（`library_discarded=true`）；
- 操作日志由 `delivery_import` 服务随事务写 outbox；后台任务自己 `oplog.begin()`。

任务参数（`jobs.params`）：`target`（records/resource）、`library_id`、`force`、
`sheet`、`header_row`、`mapping`（列下标 → 字段 key 的 dict）、`operator`、
`created_library`、`filename`。上传文件字节由 worker 从 `data_file` 读入后传入。
"""
from __future__ import annotations

import logging
import os
import tempfile
from datetime import datetime, timezone

log = logging.getLogger(__name__)


def read_delivery_rows_from_bytes(data: bytes, *, sheet: str | None = None,
                                  header_row: int | None = None, mapping: dict | None = None):
    """xlsx 字节 → (rows, meta)。校验 + 落临时文件 + `read_delivery_with_meta`，用完即删。"""
    from ..io.excel import read_delivery_with_meta, validate_xlsx_bytes
    validate_xlsx_bytes(data)
    fd, tmp_path = tempfile.mkstemp(suffix=".xlsx")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return read_delivery_with_meta(tmp_path, sheet=sheet, header_row=header_row,
                                       mapping=mapping)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def run_delivery_import_job(job_id: int, data: bytes, *,
                            target: str = "resource",
                            library_id: int | None = None,
                            force: bool = False,
                            sheet: str | None = None,
                            header_row: int | None = None,
                            mapping: dict | None = None,
                            operator: str | None = None,
                            created_library: bool = False) -> None:
    """后台任务：发货清单导入，进度写 jobs 表（执行体负责写终态）。"""
    from ..core import oplog
    from ..core.error_text import friendly_error
    from ..db import SessionLocal
    from ..models import Job
    from .jobs import JobCancelled, ensure_not_cancelled

    db = SessionLocal()
    db.info["oplog_business"] = True
    oplog.begin()
    last_result: dict = {"imported": 0, "copies": 0, "updated": 0, "skipped": 0}
    try:
        job = db.get(Job, job_id)
        if job is None:
            return

        def _touch(job_obj: Job) -> None:
            job_obj.locked_at = datetime.now(timezone.utc)

        def discard_new_library_if_empty(out: dict) -> dict:
            """新建图书库 0 条入库时回收空库；不 commit。"""
            if not created_library or not library_id:
                return out
            if int(out.get("imported") or 0) > 0:
                return out
            from .book_libraries import discard_new_library
            if discard_new_library(db, library_id):
                out["library_discarded"] = True
                out["library_id"] = None
            return out

        job.status = "running"
        job.message = "解析清单"
        job.progress = 5
        _touch(job)
        db.commit()

        if target not in ("records", "resource"):
            raise ValueError("target 必须是 resource/records")
        rows, meta = read_delivery_rows_from_bytes(
            data, sheet=sheet, header_row=header_row, mapping=mapping)
        ensure_not_cancelled(db, job_id)
        total = len(rows)
        job.message = f"解析到 {total} 行（工作表：{meta.get('sheet') or '—'}）"
        job.progress = 10
        _touch(job)
        db.commit()

        def _progress(done: int, tot: int, snap: dict) -> None:
            nonlocal last_result
            last_result = {**snap}
            job.progress = 10 + int(85 * done / max(tot, 1))
            job.message = f"导入中 {done}/{tot} 行"
            job.result = {**snap, "rows_total": total, "sheet": meta.get("sheet")}
            _touch(job)
            db.commit()                     # 进度行单独提交；下一检查点再查取消信号
            ensure_not_cancelled(db, job_id)

        def _cancel() -> None:
            ensure_not_cancelled(db, job_id)

        progress_cb = _progress if target == "records" else _progress
        if target == "records":
            from .book_libraries import resolve_library
            from .delivery_import import import_delivery_rows_to_records
            lib = resolve_library(db, library_id)
            result = import_delivery_rows_to_records(
                db, rows, lib, force, progress_cb=progress_cb, cancel_cb=_cancel)
        else:
            from ..api.import_export import _import_delivery_to_resource
            result = _import_delivery_to_resource(
                db, rows, library_id, progress_cb=progress_cb, cancel_cb=_cancel)

        result = {**result, "rows_total": total, "sheet": meta.get("sheet")}
        if target == "records":
            result = discard_new_library_if_empty(result)
        # 已提交分块的回调快照可能早于空库回收：以最终结果为准再落一次
        job.status = "done"
        job.progress = 100
        job.message = ("完成（未导入有效记录，新建空图书库已回收）"
                       if result.get("library_discarded") else "完成")
        job.result = result
        _touch(job)
        db.commit()
    except Exception as e:      # noqa: BLE001 - 任务执行体负责把终态写回 jobs
        db.rollback()
        job = db.get(Job, job_id)
        if job is None:
            return
        if isinstance(e, JobCancelled):
            result = {**last_result,
                      "library_id": library_id if target == "records" else last_result.get("library_id")}
            if target == "records" and created_library and library_id:
                try:
                    from .book_libraries import discard_new_library
                    if int(result.get("imported") or 0) == 0 and discard_new_library(db, library_id):
                        result["library_discarded"] = True
                        result["library_id"] = None
                except Exception as exc:        # noqa: BLE001 - 回收失败不掩盖取消结果
                    log.warning("[delivery-job] 取消后回收空库失败（job=%s）：%s", job_id, exc)
            job.status = "cancelled"
            job.error = None
            job.result = result
            msg = f"已停止；已提交 {result.get('imported', 0)} 条"
            if result.get("library_discarded"):
                msg += "；新建的空图书库已回收"
            job.message = msg
            db.commit()
            return
        log.warning("[delivery-job] 任务 %s 执行失败：%s", job_id, e, exc_info=True)
        job.status = "error"
        job.error = friendly_error(e)
        job.message = f"失败；已提交 {last_result.get('imported', 0)} 条"
        job.result = {**last_result, "aborted": True}
        if target == "records" and created_library and library_id:
            try:
                from .book_libraries import discard_new_library
                if int(last_result.get("imported") or 0) == 0 and discard_new_library(db, library_id):
                    job.result = {**job.result, "library_discarded": True, "library_id": None}
                    job.message += "；新建的空图书库已回收"
            except Exception as exc:            # noqa: BLE001
                log.warning("[delivery-job] 失败后回收空库失败（job=%s）：%s", job_id, exc)
        db.commit()
    finally:
        # 后台任务已脱离请求中间件：操作日志用独立会话落库，状态写失败不连累日志。
        from . import record_logs as logs_svc
        try:
            s = SessionLocal()
            try:
                logs_svc.flush(s, operator)
            finally:
                s.close()
        except Exception as exc:            # noqa: BLE001
            log.warning("[delivery-job] 写操作日志失败（job=%s）：%s", job_id, exc)
        db.close()