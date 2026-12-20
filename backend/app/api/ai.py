# -*- coding: utf-8 -*-
"""规则层优化接口（`POST /ai/optimize-local`）。

纯规则、不调用外部模型，也不查库/落库；按「规范中心」配置（`settings['optimize_rules']`，
见 `services/optimize.py`）执行。全局设置读写已拆到 `api/settings.py`。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..services import record_from_payload
from ..db import get_db
from ..core.route_meta import api

router = APIRouter(tags=["ai"])


@router.post("/ai/optimize-local")
@api(module="records", level="read")
def ai_optimize_local(payload: dict, db: Session = Depends(get_db)):
    """对未保存的字段载荷执行规则层优化（不查库、不落库）——临时副本/新建记录用。

    **按「规范中心」的配置执行**（`settings['optimize_rules']`，见 `services/optimize.py`）：
    用户在全局设置里启停哪些条目、把默认尺寸/装订/语种设成什么，这里就照做。
    未配置时 = 内置默认（全开，含 ISBN 10→13、装订缺省平装、尺寸缺省 20cm）。
    """
    from ..services.optimize import apply_optimize, optimize_rules_value
    from ..core.validators import validate

    rec = record_from_payload(payload)
    applied = apply_optimize(rec, optimize_rules_value(db))
    return {"applied": applied, "fields": payload_of_fields(rec),
            "findings": [f.__dict__ for f in validate(rec)]}


def payload_of_fields(rec):
    import json as _json
    return _json.loads(rec.to_json())
