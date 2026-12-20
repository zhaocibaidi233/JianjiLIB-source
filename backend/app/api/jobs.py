# -*- coding: utf-8 -*-
"""后台任务：批量导入提交与进度查询。"""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import (APIRouter, BackgroundTasks, Depends, File, HTTPException,
                     Query, Request, UploadFile)
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from ..core.error_text import friendly_error
from ..core.operator import operator_of
from ..db import get_db
from ..models import Job
from ..services.batch import run_iso_import_job
from ..services.batch_cataloging import run_batch_cataloging_job
from ..services.delivery_job import run_delivery_import_job
from ..services.job_dedupe import build_dedupe_key, file_sha256, find_inflight_job
from ..core.route_meta import api
from .import_export import _field_mapping_or_400, save_upload_to_temp

router = APIRouter(tags=["jobs"])


def _worker_enabled() -> bool:
    """是否由独立 worker 进程执行任务。

    ``JIANJI_WORKER_ENABLED=0`` 时回退到进程内 BackgroundTask（旧行为）；默认
    （未设置 / 非 0）入队后由 ``python -m app.worker`` 认领。
    """
    return os.environ.get("JIANJI_WORKER_ENABLED", "1").strip() not in {"0", "false", "no", "off"}


def _job_data_dir() -> Path:
    # 与 worker.py 的默认目录保持一致：backend/.job-data。
    # 本文件位于 backend/app/api/jobs.py，parents[2] 才是 backend 根目录。
    data_dir = Path(os.environ.get(
        "JIANJI_JOB_DATA_DIR",
        str(Path(__file__).resolve().parents[2] / ".job-data")))
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def _persist_temp_payload(file: UploadFile, kind: str) -> Path:
    """上传先落临时文件并校验（大小 / 非空）；返回临时路径。

    任务行入库后再原子改名 ``<job_id>.bin``：避免先插 pending 行、文件却没写盘，
    独立 worker 抢到缺文件任务残留僵尸行。
    """
    from uuid import uuid4
    return save_upload_to_temp(file, kind, _job_data_dir(), target_name=f"tmp-{uuid4().hex}")


def _attach_payload(job: Job, tmp: Path) -> None:
    """临时文件原子改名为 ``<job_id>.bin``，并把文件名写回任务参数。"""
    name = f"{job.id}.bin"
    os.replace(tmp, _job_data_dir() / name)
    job.params = {**(job.params or {}), "data_file": name}


def _job_result(db: Session, job: Job, *, deduplicated: bool) -> dict:
    """提交接口统一返回体：`deduplicated=true` 表示复用了已有在途任务。"""
    out = {"job_id": job.id, "status": job.status, "deduplicated": deduplicated}
    p = job.params or {}
    if p.get("target") == "records" and p.get("library_id"):
        from ..models import BookLibrary
        lib = db.get(BookLibrary, int(p["library_id"]))
        if lib is not None:
            out.update({"library_id": lib.id, "library_name": lib.name})
    return out


def _enqueue_or_reuse(db: Session, job: Job, tmp_payload: Path):
    """插入 pending 任务；部分唯一索引冲突时回滚并复用已有在途任务。

    插入与文件挂载在同一事务内完成（先 flush 拿 id → 文件改名 → commit），
    并发/重试请求不会看到「有任务行但没上传文件」的中间态。唯一索引冲突由数据库
    保证原子性：提交前的其他写副作用（新建图书库/改条码位数）随 rollback 一并撤销。

    返回 ``(job, deduplicated)``；冲突但查不到在途行（极小概率被同时收尾）时继续抛错。
    """
    dedupe_key = job.dedupe_key
    job_id = None
    attached = False
    try:
        db.add(job)
        try:
            db.flush()          # INSERT：触发 uq_jobs_inflight_dedupe
        except IntegrityError:
            db.rollback()
            existing = find_inflight_job(db, dedupe_key)
            if existing is None:
                raise
            tmp_payload.unlink(missing_ok=True)
            return existing, True
        job_id = job.id
        _attach_payload(job, tmp_payload)
        attached = True
        db.commit()
        return job, False
    except BaseException:
        db.rollback()
        if attached and job_id is not None:
            # 已挂载文件但提交失败：清掉孤儿文件，避免残留半成品。
            try:
                (_job_data_dir() / f"{job_id}.bin").unlink(missing_ok=True)
            except OSError:
                pass
        raise


@router.post("/jobs/import-iso")
@api(module="io")
def submit_iso_import(background: BackgroundTasks, request: Request,
                      file: UploadFile = File(...),
                      source: str = "iso-upload", target: str = "records",
                      library_id: int | None = None,
                      barcode_start: str = "",
                      force: bool = False, mapping: str = "",
                      resume_from: int = 0,
                      new_library_name: str | None = Query(None, max_length=64),
                      barcode_digits: str | None = Query(None, max_length=200),
                      db: Session = Depends(get_db)):
    """ISO 文件导入：立即返回任务 ID，进度经 GET /jobs/{id} 轮询。

    **`target` 决定落点**（与发货清单路径统一）：
      - `records`（默认）：**图书库**。`library_id` = 图书库 id（不传 → 默认图书库）。
        每条记录都要有条码：记录自带（`905` / `995`）或由 `barcode_start`
        （前缀 + 起始号，如 `A00000001`）生成；都没有的记录**不入库**
        （旧实现不建馆藏，会留下"有条目无条码"的脏记录）。
        `force=true` 可放行质检 ERROR 的记录。
      - `resource`：**资源库**。`library_id` = 资源库 id（不传 → 「手工导入」库），按 ISBN 去重。

    `mapping`：字段映射（JSON 字符串 `{"源 tag$code": "目标 tag$code"}`），
    如 `{"909$b": "905$f"}` —— 把书商数据里我们不认的字段搬到我们的字段上。

    `new_library_name` / `barcode_digits`（仅 `target=records`）：导入时可直接
    新建图书库并/或快捷设置该库允许的条码位数（JSON 数组或逗号分隔）。

    传了不存在的 id → **当场 404**，不会白跑一个必然失败的任务。

    **在途去重（幂等）**：按「操作人 + 任务类型 + 文件内容 SHA-256 + 规范化参数」
    生成 dedupe key；同一键在 pending/running/cancelling 期间只保留一条任务，
    重复提交/并发/网络重试会复用已有任务并返回 `{"job_id": <原任务>, "deduplicated": true}`，
    不会重复入库；任务结束（done/error/cancelled）后可正常再次提交。
    """
    if target not in ("resource", "records"):
        raise HTTPException(400, "target 必须是 resource/records")
    new_lib_name = (new_library_name or "").strip()
    if new_lib_name and target != "records":
        raise HTTPException(400, "只有导入图书库时才能新建图书库")
    # 先做全部无副作用校验（坏参数/坏文件不入队、也不留下新建库副作用）。
    digits = None
    if target == "records":
        from ..services.barcode_settings import parse_barcode_digits_param
        try:
            digits = parse_barcode_digits_param(barcode_digits)
        except ValueError as e:
            raise HTTPException(400, str(e))
    elif library_id:
        from ..models import ResourceLibrary
        if db.get(ResourceLibrary, library_id) is None:
            raise HTTPException(404, f"资源库不存在：{library_id}")

    start = (barcode_start or "").strip()
    if start:
        from ..services.batch import make_barcode_allocator
        try:
            make_barcode_allocator(start)             # 起始号非法 → 当场 400
        except ValueError as e:
            raise HTTPException(400, str(e))

    fmap = _field_mapping_or_400(mapping)

    if resume_from < 0:
        raise HTTPException(400, "resume_from 不能为负数")
    # 署名在**提交时**取一次就存进任务参数：后台任务跑起来时请求已经结束，
    # `request.state` 早就没了（的"这批是谁导的"就靠这一句）。
    who = operator_of(request)
    canonical = {
        "source": source,
        "target": target,
        "library_id": None if new_lib_name else library_id,
        "new_library_name": new_lib_name or None,
        "barcode_digits": digits,
        "barcode_start": start or None,
        "force": bool(force),
        "mapping": fmap or None,
        "resume_from": int(resume_from),
    }
    # 上传先落临时文件并校验（大小 / 非空）；内容摘要与去重预查都在任何写库副作用之前。
    tmp_payload = _persist_temp_payload(file, "iso")
    try:
        dedupe_key = build_dedupe_key("import-iso", who, file_sha256(tmp_payload), canonical)
        existing = find_inflight_job(db, dedupe_key)
        if existing is not None:
            return _job_result(db, existing, deduplicated=True)

        lib = None
        created_library = False
        if target == "records":
            # 校验/创建目标库与位数：坏 id、重名、非法位数当场报错；与任务行同一事务提交。
            from ..services.book_libraries import apply_import_library
            try:
                lib = apply_import_library(db, library_id, new_lib_name, digits)
            except ValueError as e:
                db.rollback()
                # 并发竞态兜底：新库刚被同键的胜出请求建好（同名 409）时，优先复用其任务。
                existing = find_inflight_job(db, dedupe_key)
                if existing is not None:
                    return _job_result(db, existing, deduplicated=True)
                msg = str(e)
                raise HTTPException(409 if "同名" in msg else 404 if "不存在" in msg else 400, msg)
            library_id = lib.id
            created_library = bool(new_lib_name)

        job = Job(type="import-iso", dedupe_key=dedupe_key,
                  params={"filename": file.filename, "source": source,
                          "target": target, "library_id": library_id,
                          "barcode_start": start or None,
                          "operator": who,
                          "mapping": fmap or None,
                          "force": force,
                          "resume_from": resume_from,
                          "created_library": created_library})
        job, deduplicated = _enqueue_or_reuse(db, job, tmp_payload)
        if deduplicated:
            return _job_result(db, job, deduplicated=True)

        if not _worker_enabled():
            data = (_job_data_dir() / job.params["data_file"]).read_bytes()
            background.add_task(run_iso_import_job, job.id, data, source, library_id,
                                target, start or None, force, fmap, who,
                                created_library=created_library,
                                resume_from=resume_from)
        return _job_result(db, job, deduplicated=False)
    finally:
        tmp_payload.unlink(missing_ok=True)


@router.post("/jobs/import-delivery-excel")
@api(module="io")
def submit_delivery_excel_import(background: BackgroundTasks, request: Request,
                                 file: UploadFile = File(...),
                                 target: str = "resource",
                                 library_id: int | None = None,
                                 force: bool = False,
                                 sheet: str | None = None,
                                 header_row: int | None = None,
                                 mapping: str = "",
                                 new_library_name: str | None = Query(None, max_length=64),
                                 barcode_digits: str | None = Query(None, max_length=200),
                                 db: Session = Depends(get_db)):
    """发货清单 Excel **后台导入**：立即返回任务 ID，进度经 GET /jobs/{id} 轮询。

    参数与同步接口 `POST /api/import/delivery-excel`（create=true）同口径；区别是
    大清单不再占用请求连接等几分钟，改为 `jobs.type="import-delivery-excel"` 由
    独立 worker（或 `JIANJI_WORKER_ENABLED=0` 时的进程内 BackgroundTask）执行：
    每 500 行（图书库）/ 200 行（资源库）提交分块并写进度，可在任务页停止，
    已提交分块保留；新建的空图书库若 0 条入库自动回收。

    **在途去重（幂等）**：同操作人 + 同文件内容 + 同规范化参数在任务未结束时重复提交，
    复用已有任务并返回 `deduplicated=true`；不同文件/不同参数各自独立；任务结束
    （done/error/cancelled）后同一请求可再次提交。
    """
    if target not in ("resource", "records"):
        raise HTTPException(400, "target 必须是 resource/records")
    mp = None
    if mapping:
        try:
            mp = json.loads(mapping)
            if not isinstance(mp, dict):
                raise ValueError
        except Exception:
            raise HTTPException(400, "mapping 必须是 JSON 对象（列下标 -> 字段名）")
    new_lib_name = (new_library_name or "").strip()
    if new_lib_name and target != "records":
        raise HTTPException(400, "只有导入图书库时才能新建图书库")
    digits = None
    if target == "records":
        from ..services.barcode_settings import parse_barcode_digits_param
        try:
            digits = parse_barcode_digits_param(barcode_digits)
        except ValueError as e:
            raise HTTPException(400, str(e))
    elif library_id:
        from ..models import ResourceLibrary
        if db.get(ResourceLibrary, library_id) is None:
            raise HTTPException(404, f"资源库不存在：{library_id}")

    who = operator_of(request)
    canonical = {
        "target": target,
        "library_id": None if new_lib_name else library_id,
        "new_library_name": new_lib_name or None,
        "barcode_digits": digits,
        "force": bool(force),
        "sheet": sheet or None,
        "header_row": header_row,
        "mapping": mp or None,
    }
    tmp_payload = _persist_temp_payload(file, "xlsx")
    try:
        dedupe_key = build_dedupe_key("import-delivery-excel", who,
                                      file_sha256(tmp_payload), canonical)
        existing = find_inflight_job(db, dedupe_key)
        if existing is not None:
            return _job_result(db, existing, deduplicated=True)

        lib = None
        created_library = False
        if target == "records":
            from ..services.book_libraries import apply_import_library
            try:
                lib = apply_import_library(db, library_id, new_lib_name, digits)
            except ValueError as e:
                db.rollback()
                # 并发竞态兜底：新库刚被同键的胜出请求建好（同名 409）时，优先复用其任务。
                existing = find_inflight_job(db, dedupe_key)
                if existing is not None:
                    return _job_result(db, existing, deduplicated=True)
                msg = str(e)
                raise HTTPException(409 if "同名" in msg else 404 if "不存在" in msg else 400, msg)
            library_id = lib.id
            created_library = bool(new_lib_name)

        params = {"filename": file.filename, "target": target, "library_id": library_id,
                  "force": force, "sheet": sheet, "header_row": header_row,
                  "mapping": mp, "operator": who, "created_library": created_library}
        job = Job(type="import-delivery-excel", dedupe_key=dedupe_key, params=params)
        job, deduplicated = _enqueue_or_reuse(db, job, tmp_payload)
        if deduplicated:
            return _job_result(db, job, deduplicated=True)

        if not _worker_enabled():
            data = (_job_data_dir() / job.params["data_file"]).read_bytes()
            background.add_task(run_delivery_import_job, job.id, data, target=target,
                                library_id=library_id, force=force, sheet=sheet,
                                header_row=header_row, mapping=mp, operator=who,
                                created_library=created_library)
        return _job_result(db, job, deduplicated=False)
    finally:
        tmp_payload.unlink(missing_ok=True)


@router.post("/jobs/batch-cataloging")
@api(module="io")
def submit_batch_cataloging(background: BackgroundTasks, request: Request,
                            file: UploadFile = File(...),
                            use_remote: bool = True, db: Session = Depends(get_db)):
    """批量套录：发货清单逐行 查重→本地资源库→Z39.50→自动入库（status=review 待校对）。

    **在途去重（幂等）**：同操作人 + 同文件内容 + 同 `use_remote` 任务未结束时重复提交，
    复用已有任务（`deduplicated=true`），不重复套录/入库；终态后可再次提交。
    """
    who = operator_of(request)
    tmp_payload = _persist_temp_payload(file, "xlsx")
    try:
        canonical = {"use_remote": bool(use_remote)}
        dedupe_key = build_dedupe_key("batch-cataloging", who,
                                      file_sha256(tmp_payload), canonical)
        existing = find_inflight_job(db, dedupe_key)
        if existing is not None:
            return _job_result(db, existing, deduplicated=True)

        job = Job(type="batch-cataloging", dedupe_key=dedupe_key,
                  params={"filename": file.filename, "use_remote": use_remote,
                          "operator": who})
        job, deduplicated = _enqueue_or_reuse(db, job, tmp_payload)
        if deduplicated:
            return _job_result(db, job, deduplicated=True)

        if not _worker_enabled():
            data = (_job_data_dir() / job.params["data_file"]).read_bytes()
            background.add_task(run_batch_cataloging_job, job.id, data, use_remote)
        return _job_result(db, job, deduplicated=False)
    finally:
        tmp_payload.unlink(missing_ok=True)


@router.post("/jobs/{job_id}/cancel")
@api(module="io")
def cancel_job(job_id: int, db: Session = Depends(get_db)):
    """停止后台任务：排队中的直接取消；执行中的写入 cancelling 信号，任务在下一个
    检查点/进度点自行收尾为 cancelled（已提交的部分数据保留）。"""
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "任务不存在")
    if job.status == "pending":
        job.status = "cancelled"
        job.message = "已取消（尚未开始）"
        db.commit()
        return {"job_id": job.id, "status": job.status, "message": "任务已取消"}
    if job.status == "running":
        job.status = "cancelling"
        job.message = "正在停止…"
        db.commit()
        return {"job_id": job.id, "status": job.status,
                "message": "已发送停止请求，任务将在当前处理单元完成后停下"}
    if job.status == "cancelling":
        return {"job_id": job.id, "status": job.status, "message": "任务正在停止…"}
    raise HTTPException(400, f"任务已结束，无法停止（当前状态：{job.status}）")


@router.delete("/jobs/{job_id}")
@api(module="io")
def delete_job(job_id: int, db: Session = Depends(get_db)):
    """删除一条已结束的任务记录（done/error/cancelled）。

    进行中的任务必须先停止，避免删除运行中存在竞态。任务上传文件（若仍残留）
    一并清理；已导入的数据不受影响。
    """
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "任务不存在")
    if job.status not in ("done", "error", "cancelled"):
        raise HTTPException(400, "任务尚未结束，请先停止任务后再删除")
    data_file = str((job.params or {}).get("data_file") or "")
    payload = None
    if data_file:
        base = _job_data_dir().resolve()
        candidate = Path(data_file)
        if not candidate.is_absolute():
            candidate = base / candidate
        try:
            resolved = candidate.resolve()
            if resolved == base or base in resolved.parents:
                payload = resolved
        except OSError:
            payload = None
    db.delete(job)
    db.commit()
    if payload is not None:
        try:
            payload.unlink(missing_ok=True)
        except OSError:
            pass
    return {"deleted": True, "job_id": job_id}


@router.get("/jobs")
@api(module="io")
def list_jobs(db: Session = Depends(get_db)):
    jobs = db.query(Job).order_by(Job.id.desc()).limit(20).all()
    return [{"id": j.id, "type": j.type, "status": j.status, "progress": j.progress,
             "message": j.message, "result": j.result,
             "error": friendly_error(j.error) if j.error else None,
             "created_at": str(j.created_at)} for j in jobs]


@router.post("/jobs/{job_id}/missed-to-draft")
@api(module="io")
def missed_to_draft(job_id: int, library_id: int | None = None,
                    db: Session = Depends(get_db)):
    """把某次「批量套录」的**未命中行**转成资源库待编目草稿。

    未命中 = 全部套录源都没查到 MARC，这些书要人工/AI 原始编目。任务结果里已经带着
    这些行的**完整字段**（见 `batch_cataloging._missed`），所以这里不必再让用户上传
    一次清单。落到资源库后，编目员在「资源库」页逐条「载入编目」即可。

    - 未传 `library_id` → 落到「套录未命中草稿」库（缺则自动创建）；
    - 传了不存在的 id → **404**；
    - 按 ISBN upsert：**重复点击不会翻倍**（同 ISBN 走更新）。
    """
    from ..io.excel import row_from_json, row_to_draft_record
    from ..models import ResourceLibrary, ResourceRecordORM
    from ..services.batch_cataloging import MISSED_DRAFT_LIBRARY_NAME
    from ..services.resource_cache import upsert_resource_record

    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "任务不存在")
    if job.type != "batch-cataloging":
        raise HTTPException(400, "该任务不是「批量套录」，没有未命中清单")
    if job.status != "done":
        raise HTTPException(400, f"任务尚未完成（当前 {job.status}），完成后才能转草稿")
    rows = ((job.result or {}).get("missed") or [])
    if not rows:
        raise HTTPException(400, "本次套录没有未命中行，无需转草稿")

    if library_id:
        lib = db.get(ResourceLibrary, library_id)
        if lib is None:
            raise HTTPException(404, f"资源库不存在：{library_id}")
    else:
        lib = (db.query(ResourceLibrary)
               .filter(ResourceLibrary.name == MISSED_DRAFT_LIBRARY_NAME).first())
        if lib is None:
            lib = ResourceLibrary(name=MISSED_DRAFT_LIBRARY_NAME,
                                  origin="批量套录未命中行生成的待编目草稿", enabled=True)
            db.add(lib)
            db.flush()

    added = updated = skipped = 0
    errors = []
    for index, d in enumerate(rows, 1):
        try:
            # 包括 JSON 还原与 MARC 构造；异常只回滚此行，不撤销新库与前面的成功行。
            with db.begin_nested():
                row = row_from_json(d)
                if not (row.title or "").strip():
                    skipped += 1
                    continue
                rec = row_to_draft_record(row)
                action = upsert_resource_record(db, rec, lib.id, source_tag="套录未命中")
                db.flush()
        except Exception as exc:
            # 连接中断、死锁等操作故障不应伪装成坏行。
            if isinstance(exc, SQLAlchemyError) and not isinstance(exc, (DataError, IntegrityError)):
                raise
            skipped += 1
            errors.append({"row": index, "reason": friendly_error(exc)})
            continue
        if action == "updated":
            updated += 1
        else:
            added += 1
    db.flush()
    # record_count 以表内实况为准（与其它导入路径同口径）
    lib.record_count = (db.query(ResourceRecordORM)
                        .filter(ResourceRecordORM.library_id == lib.id).count())
    db.commit()
    return {"library": lib.name, "library_id": lib.id,
            "imported": added, "updated": updated, "skipped": skipped,
            "errors": errors[:50], "error_count": len(errors),
            "record_count": lib.record_count}


@router.get("/jobs/{job_id}")
@api(module="io")
def get_job(job_id: int, db: Session = Depends(get_db)):
    j = db.get(Job, job_id)
    if j is None:
        raise HTTPException(404, "任务不存在")
    return {"id": j.id, "type": j.type, "status": j.status, "progress": j.progress,
            "message": j.message, "result": j.result,
            "error": friendly_error(j.error) if j.error else None}
