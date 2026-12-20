# -*- coding: utf-8 -*-
"""本轮「已知问题清零」定向回归。

覆盖：
  - 发货清单后台任务（records / resource / 取消 / 新建空库回收 / worker 分发）；
  - `/api/circulation/overdue/*` 的 PII 模块归属改为 readers（只读 circulation 不可见）；
  - 荐购备案独立写 filed_by/filed_at，不再复用 reviewed_by/reviewed_at；
  - 工作台 catalog_todos / catalog_kpis 真实数据与空库结构；
  - `/api/ai.py` 拆分后 settings 路由与原路径不变。
"""
from __future__ import annotations

import io
from datetime import datetime, timezone
from types import SimpleNamespace

import openpyxl

from app.db import SessionLocal
from app.models import (BookLibrary, HoldingORM, Job, RecordORM,
                        ResourceLibrary, ResourceRecordORM)
from conftest import make_library, make_record


# ---------------------------------------------------------------------------
# 发货清单 xlsx 造数
# ---------------------------------------------------------------------------

HEADERS = ["序号", "条码号", "书名", "书号", "中图分类", "分类号", "书次号",
           "出版社", "出版年", "定价"]


def _delivery_xlsx(rows: list[list[str]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(HEADERS)
    for i, row in enumerate(rows, 1):
        ws.append([str(i), *row])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _valid_row(barcode: str, title: str, isbn: str, cls: str = "I247.5",
               book_no: str = "001", publisher: str = "测试出版社") -> list[str]:
    return [barcode, title, isbn, cls, cls, book_no, publisher, "2024", "39.00"]


def _make_job(db, **params) -> Job:
    job = Job(type="import-delivery-excel", status="pending", params=params)
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def test_delivery_job_records_import_completes(db):
    from app.services.delivery_job import run_delivery_import_job
    from app.services.barcode_settings import set_library_barcode_digits

    lib = make_library(db, "后台发货清单库")
    set_library_barcode_digits(db, lib.id, [8])
    db.commit()
    data = _delivery_xlsx([
        _valid_row("10000001", "后台任务图书甲", "9780306406157", book_no="001"),
        _valid_row("10000002", "后台任务图书乙", "9783161484100", book_no="002"),
    ])
    job = _make_job(db, target="records", library_id=lib.id)

    run_delivery_import_job(job.id, data, target="records", library_id=lib.id,
                            operator="tester")

    db.expire_all()
    done = db.get(Job, job.id)
    assert done.status == "done"
    assert done.progress == 100
    assert done.result["imported"] == 2
    assert done.result["copies"] == 2
    assert done.result["rows_total"] == 2
    assert done.result["sheet"] == "Sheet1"
    assert db.query(RecordORM).filter(RecordORM.library_id == lib.id).count() == 2
    assert db.query(HoldingORM).filter(HoldingORM.library_id == lib.id).count() == 2
    barcodes = {h.barcode for h in db.query(HoldingORM)
                .filter(HoldingORM.library_id == lib.id).all()}
    assert barcodes == {"10000001", "10000002"}


def test_delivery_job_resource_import_completes(db):
    from app.services.delivery_job import run_delivery_import_job

    res_lib = ResourceLibrary(name="后台资源草稿")
    db.add(res_lib)
    db.commit()
    db.refresh(res_lib)
    data = _delivery_xlsx([
        _valid_row("20000001", "资源草稿图书甲", "9780306406157", book_no="001"),
        _valid_row("20000002", "资源草稿图书乙", "9783161484100", book_no="002"),
    ])
    job = _make_job(db, target="resource", library_id=res_lib.id)

    run_delivery_import_job(job.id, data, target="resource",
                            library_id=res_lib.id, operator="tester")

    db.expire_all()
    done = db.get(Job, job.id)
    assert done.status == "done"
    assert done.progress == 100
    assert done.result["target"] == "resource"
    assert done.result["imported"] == 2
    assert done.result["library_id"] == res_lib.id
    assert db.query(ResourceRecordORM).filter(
        ResourceRecordORM.library_id == res_lib.id).count() == 2


def test_delivery_job_cancel_requested_marks_cancelled(db, monkeypatch):
    from app.services import delivery_job
    from app.services.barcode_settings import set_library_barcode_digits

    lib = make_library(db, "取消发货清单库")
    set_library_barcode_digits(db, lib.id, [8])
    db.commit()
    data = _delivery_xlsx([_valid_row("30000001", "取消图书", "9780306406157")])
    job = _make_job(db, target="records", library_id=lib.id)

    real_read = delivery_job.read_delivery_rows_from_bytes

    def read_then_cancel(raw, **kwargs):
        out = real_read(raw, **kwargs)
        # 模拟任务运行中另一会话 POST /jobs/{id}/cancel 把状态置为 cancelling
        s = SessionLocal()
        try:
            s.query(Job).filter(Job.id == job.id).update({"status": "cancelling"})
            s.commit()
        finally:
            s.close()
        return out

    monkeypatch.setattr(delivery_job, "read_delivery_rows_from_bytes", read_then_cancel)

    delivery_job.run_delivery_import_job(job.id, data, target="records",
                                         library_id=lib.id, operator="tester")

    db.expire_all()
    done = db.get(Job, job.id)
    assert done.status == "cancelled"
    assert done.error is None
    assert "已停止" in done.message
    assert done.result["imported"] == 0
    assert db.query(RecordORM).filter(RecordORM.library_id == lib.id).count() == 0


def test_delivery_job_empty_new_library_discarded(db):
    from app.services.delivery_job import run_delivery_import_job
    from app.services.barcode_settings import set_library_barcode_digits

    lib = make_library(db, "待回收空库")
    set_library_barcode_digits(db, lib.id, [8])
    db.commit()
    lib_id = lib.id
    # 条码位数不符合（7 位 vs 允许 8 位）→ 0 条入库 → 新建库应回收
    data = _delivery_xlsx([_valid_row("4000001", "不合格条码图书", "9780306406157")])
    job = _make_job(db, target="records", library_id=lib_id, created_library=True)

    run_delivery_import_job(job.id, data, target="records", library_id=lib_id,
                            created_library=True, operator="tester")

    db.expire_all()
    done = db.get(Job, job.id)
    assert done.status == "done"
    assert done.result["imported"] == 0
    assert done.result["library_discarded"] is True
    assert done.result["library_id"] is None
    assert "回收" in done.message
    assert db.get(BookLibrary, lib_id) is None


def test_worker_dispatches_delivery_excel_job(db, monkeypatch):
    """走真实 worker.run_once：认领 → run_job 分发 → 落库 → 清理上传文件。"""
    from app import worker
    from app.services.barcode_settings import set_library_barcode_digits

    monkeypatch.setattr(worker, "_DATA_DIR", _tmp_data_dir())
    lib = make_library(db, "worker发货清单库")
    set_library_barcode_digits(db, lib.id, [8])
    db.commit()
    data = _delivery_xlsx([_valid_row("50000001", "worker 图书", "9780306406157")])
    name = "delivery-worker-test.xlsx"
    (worker.job_data_dir() / name).write_bytes(data)
    job = Job(type="import-delivery-excel", status="pending",
              params={"target": "records", "library_id": lib.id, "operator": "worker-test",
                      "created_library": False, "data_file": name})
    db.add(job)
    db.commit()
    db.refresh(job)

    ran = worker.run_once(db)

    assert ran is not None and ran.id == job.id
    db.expire_all()
    done = db.get(Job, job.id)
    assert done.status == "done"
    assert done.result["imported"] == 1
    assert db.query(RecordORM).filter(RecordORM.library_id == lib.id).count() == 1
    assert not (worker.job_data_dir() / name).exists()


def _tmp_data_dir():
    import tempfile
    from pathlib import Path
    return Path(tempfile.mkdtemp(prefix="jianji-jobdata-"))


# ---------------------------------------------------------------------------
# perm：逾期催还（含读者姓名/证号/电话）归 readers 模块
# ---------------------------------------------------------------------------

def test_overdue_pii_routes_belong_to_readers_module():
    from app.core.perm import module_for_path

    assert module_for_path("/api/circulation/overdue/notices") == "readers"
    assert module_for_path("/api/circulation/overdue/export") == "readers"
    assert module_for_path("/api/circulation/loans") == "circulation"


def test_route_meta_overdue_declares_readers_module():
    from app.api.circulation import router

    by_path = {}
    for route in router.routes:
        meta = getattr(route, "perm_meta", None) or getattr(route, "route_meta", None)
        if meta is not None:
            by_path[getattr(route, "path", "")] = meta
    # 路由装饰器已在路由对象上留 module；退一步直接检查函数属性
    from app.api import circulation as circ
    for fn in (circ.overdue_notices, circ.export_overdue):
        declared = getattr(fn, "_api_meta", None) or getattr(fn, "api_meta", None)
        if declared is not None:
            assert declared.get("module") == "readers"
    src = open(circ.__file__, encoding="utf-8").read()
    assert src.count('@api(module="readers")') >= 2


# ---------------------------------------------------------------------------
# 荐购：备案独立留痕
# ---------------------------------------------------------------------------

def test_acquisition_filed_uses_filed_by_not_reviewed_by(db):
    from app.api.acquisitions import AcqIn, StageIn, create_request, move_stage
    from app.models import AcquisitionRequestORM

    make_library(db, "荐购测试库")
    db.commit()

    def req(name: str):
        return SimpleNamespace(state=SimpleNamespace(username=name), headers={})

    from app.models import ACQ_APPROVED, ACQ_FILED, ACQ_REVIEWED

    created = create_request(AcqIn(title="荐购图书", source_type="READER"), req("提出人"), db)
    rid = created["id"]
    move_stage(rid, StageIn(stage=ACQ_REVIEWED, note="审议通过"), req("审议员"), db)
    row = db.get(AcquisitionRequestORM, rid)
    assert row.reviewed_by == "审议员"
    reviewed_at = row.reviewed_at
    assert reviewed_at is not None
    assert row.filed_by is None and row.filed_at is None

    move_stage(rid, StageIn(stage=ACQ_APPROVED), req("审批员"), db)
    row = db.get(AcquisitionRequestORM, rid)
    approved_at = row.reviewed_at
    assert row.reviewed_by == "审批员"

    out = move_stage(rid, StageIn(stage=ACQ_FILED, approval_ref="批〔2026〕1号"),
                     req("备案员"), db)
    db.expire_all()
    row = db.get(AcquisitionRequestORM, rid)
    assert row.stage == ACQ_FILED
    assert row.filed_by == "备案员"
    assert row.filed_at is not None
    # 备案不改写审议人/审议时间
    assert row.reviewed_by == "审批员"
    assert row.reviewed_at == approved_at
    assert row.reviewed_at != reviewed_at or approved_at == reviewed_at
    assert out["filed_by"] == "备案员"
    assert out["filed_at"] is not None
    assert out["reviewed_by"] == "审批员"


# ---------------------------------------------------------------------------
# 仪表盘：catalog_todos / catalog_kpis
# ---------------------------------------------------------------------------

def _dashboard(db, **kwargs):
    from app.api.dashboard import dashboard
    request = SimpleNamespace(state=SimpleNamespace(), headers={})
    return dashboard(request=request, db=db, **{**{"library_id": None}, **kwargs})


def test_dashboard_empty_library_has_catalog_fields(db):
    out = _dashboard(db)
    assert out["catalog_todos"] == []
    assert out["catalog_kpis"] == {"today_titles": 0, "month_titles": 0}


def test_dashboard_catalog_todos_and_kpis_real_data(db):
    lib = make_library(db, "仪表盘编目库")
    db.flush()
    rec1, _ = make_record(db, lib.id, title="正常图书", barcode="DB000001", class_no="I247")
    # 缺分类号
    rec2 = RecordORM(library_id=lib.id, marc_raw=b"", leader=" " * 24,
                     fields=[{"tag": "200", "sf": [["a", "缺分类图书"]]}],
                     source="test", title_norm="缺分类图书", class_no=None,
                     isbn_norm="9780306406157")
    db.add(rec2)
    # 同 ISBN 的另一条（重复）+ 分类号格式异常 + 无馆藏（缺条码）
    rec3 = RecordORM(library_id=lib.id, marc_raw=b"", leader=" " * 24,
                     fields=[{"tag": "200", "sf": [["a", "重复ISBN图书"]]}],
                     source="test", title_norm="重复ISBN图书", class_no="1234",
                     isbn_norm="9780306406157")
    db.add(rec3)
    db.flush()
    # 905 漂移：rec1 的在架馆藏手工再加一册但不重建 905
    db.add(HoldingORM(record_id=rec1.id, library_id=lib.id, barcode="DB000002",
                      accession_no="DB000002", acquired_at=datetime.now(timezone.utc),
                      call_no="I247/1", status="AVAILABLE"))
    # 进行中的导入任务
    db.add(Job(type="import-delivery-excel", status="running", params={}))
    db.commit()

    out = _dashboard(db, library_id=lib.id)
    todos = {t["kind"]: t for t in out["catalog_todos"]}
    assert todos["missing_barcode"]["count"] == 2          # rec2/rec3 无馆藏
    assert todos["missing_barcode"]["link"] == "/admin/inspect"
    assert todos["missing_class"]["count"] == 1            # rec2
    assert todos["quality_failed"]["count"] == 2           # rec3 分类号异常 + rec1 905 漂移
    assert "905" in todos["quality_failed"]["detail"]
    assert todos["duplicate_isbn"]["count"] == 1           # 9780306406157 两条
    assert todos["running_import"]["count"] == 1
    assert todos["running_import"]["link"] == "/admin/io"
    for t in out["catalog_todos"]:
        assert set(t) == {"kind", "label", "count", "detail", "link"}
    assert out["catalog_kpis"]["today_titles"] >= 2
    assert out["catalog_kpis"]["month_titles"] >= out["catalog_kpis"]["today_titles"]


def test_dashboard_kpis_only_counts_current_library(db):
    lib_a = make_library(db, "A馆")
    lib_b = make_library(db, "B馆")
    db.flush()
    make_record(db, lib_a.id, title="A馆书", barcode="KA000001")
    make_record(db, lib_b.id, title="B馆书", barcode="KB000001")
    db.commit()
    out = _dashboard(db, library_id=lib_a.id)
    kinds = {t["kind"] for t in out["catalog_todos"]}
    assert "missing_barcode" not in kinds and "duplicate_isbn" not in kinds
    assert out["catalog_kpis"]["today_titles"] == 1
    assert out["kpis"]["title_count"] == 1
    assert _dashboard(db, library_id=lib_b.id)["catalog_kpis"]["today_titles"] == 1


# ---------------------------------------------------------------------------
# ai.py 拆分后路由归属
# ---------------------------------------------------------------------------

def test_ai_and_settings_routers_split():
    from app.api import ai as ai_mod
    from app.api import settings as settings_mod

    ai_paths = {getattr(r, "path", "") for r in ai_mod.router.routes}
    settings_paths = {getattr(r, "path", "") for r in settings_mod.router.routes}
    assert ai_paths == {"/ai/optimize-local"}
    assert any(p.startswith("/settings/optimize") for p in settings_paths)
    assert any(p.startswith("/settings/{key}") for p in settings_paths)
    assert all(not p.startswith("/settings") for p in ai_paths)

def test_seed_demo_script_runs_and_sets_barcode_digits(db):
    """演示数据脚本（item 10）：不传不存在的 status 参数、8 位演示条码有位数授权、可重跑幂等。"""
    import importlib.util
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts" / "seed_demo.py"
    spec = importlib.util.spec_from_file_location("seed_demo_under_test", script)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)

    mod.seed("StrongPass123!")
    assert db.query(RecordORM).filter(RecordORM.source == "demo").count() >= 1
    from app.models import BookLibrary
    from app.services.barcode_settings import barcode_digits_list
    lib = db.query(BookLibrary).filter(BookLibrary.name == mod.LIBRARY_NAME).one()
    assert 8 in barcode_digits_list(db, lib.id)
    assert db.query(HoldingORM).filter(HoldingORM.library_id == lib.id).count() >= 1

    # 幂等：第二次直接跳过，不重复灌数
    before = db.query(RecordORM).filter(RecordORM.source == "demo").count()
    mod.seed("StrongPass123!")
    db.expire_all()
    assert db.query(RecordORM).filter(RecordORM.source == "demo").count() == before

