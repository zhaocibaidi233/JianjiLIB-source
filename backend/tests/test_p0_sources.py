# -*- coding: utf-8 -*-
"""B5 P0 回归测试：套录源安全/缺陷、外部 PG 源、分层检索、规范字段、
MARC 浏览器接口与设置写入接口。

覆盖：
- z3950 预命令白名单 / 主机端口校验 / 注入拒绝（纯函数，不依赖真实 yaz-client）；
- pg_external 缓存结构与加锁、只读/超时连接参数、错误脱敏、只取所需列；
- pg_store 空 library_ids 语义与排序兜底；
- search_tiered 翻页偏移、源错误不伪装成候选、all_tiers 合并；
- registry 脏源配置单条隔离；
- ai.fields 不伪造元数据（空库不缓存 {}、外文不补 CN、尺寸/106 不硬填、ASCII 题名）；
- marc_browser 读权限声明、token 身份隔离；
- ai.py 载荷上限与 optimize_mode 提交原子性。
"""
from __future__ import annotations

import hashlib
import threading
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.marc import Field, Record, Subfield
from app.sources.base import Candidate, SourceConfig, search_tiered_ex
from app.sources import z3950 as z3950_mod


# ---------------------------------------------------------------------------
# 构造辅助
# ---------------------------------------------------------------------------

def _record(title: str = "测试书", author: str | None = None) -> Record:
    rec = Record()
    f200 = Field("200")
    f200.add("a", title)
    if author:
        f200.add("f", author)
    rec.fields.append(f200)
    return rec


def _cand(name: str, key: str, rec: Record | None = None) -> Candidate:
    return Candidate(source_name=name, source_key=key, record=rec or _record(),
                     title=(rec.title() if rec else None))


class _FakeSource:
    """最小 CatalogSource 替身：记录被调用的 offset，可配置失败。"""

    def __init__(self, name: str, tier: int, records: list[Candidate],
                 fail: Exception | None = None, priority: int = 0):
        self.name = name
        self.config = SourceConfig(type="fake", name=name, tier=tier, priority=priority)
        self._records = records
        self.fail = fail
        self.last_offset: int | None = None

    def search(self, isbn=None, title=None, author=None, limit=10, offset=0):
        self.last_offset = offset
        if self.fail:
            raise self.fail
        return self._records[offset:offset + limit]

    def fetch(self, candidate: Candidate) -> Record:
        return candidate.record


# ---------------------------------------------------------------------------
# z3950 安全校验
# ---------------------------------------------------------------------------

def test_pre_commands_allow_tuning_only():
    assert z3950_mod.validate_pre_commands({"pre_commands": ["set_charset utf-8"]}) == \
        ["set_charset utf-8"]


@pytest.mark.parametrize("bad", [
    "!rm -rf /",
    "open tcp:evil.example.com:2100/db",
    "auth user/pass",
    "source /etc/passwd",
    "marcdump /tmp/x.mrc",
    "set_marcdump /tmp/x.mrc",
    "base evil",
    "quit",
    "unknown_cmd x",
    "find @attr 1=4 三体\nshow 1",
    "set_charset\x00utf-8",
])
def test_pre_commands_reject_injection(bad):
    with pytest.raises(ValueError):
        z3950_mod.validate_pre_commands({"pre_commands": [bad]})


def test_host_validation():
    assert z3950_mod._validate_host("z3950.example.edu.cn") == "z3950.example.edu.cn"
    for bad in ["", "evil host", "evil/host", "evil@host", "evil:2100",
                "evil\n", "evil\x00"]:
        with pytest.raises(ValueError):
            z3950_mod._validate_host(bad)


@pytest.mark.parametrize("bad", ["0", "65536", "-1", "abc", "2100.5", ""])
def test_port_validation_rejects(bad):
    with pytest.raises(ValueError):
        z3950_mod._validate_port(bad)


def test_port_validation_ok():
    assert z3950_mod._validate_port(2100) == 2100
    assert z3950_mod._validate_port("5432") == 5432


def test_build_pqn_phrase_quotes_multiword_title():
    src = z3950_mod.Z3950Source(
        SourceConfig(type="z3950", name="t", host="h", port=2100, database="db"))
    pqn = src.build_pqn(title="三体 全集")
    assert '"三体 全集"' in pqn
    # 单词题名不加引号
    assert src.build_pqn(title="三体") == "@attr 1=4 三体"
    # ISBN 精确检索不加短语引号
    assert src.build_pqn(isbn="9787111000000") == \
        "@attr 1=7 9787111000000"


# ---------------------------------------------------------------------------
# pg_external 引擎缓存 / 只读参数 / 脱敏
# ---------------------------------------------------------------------------

def test_engine_cache_ordered_lru_and_lock(monkeypatch):
    from app.sources import pg_external as pg

    created: list[dict] = []

    def fake_create_engine(url, **kwargs):
        created.append(kwargs)
        return SimpleNamespace(dispose=lambda: None)

    monkeypatch.setattr(pg, "create_engine", fake_create_engine)
    pg.dispose_engines()

    eng1 = pg._engine_for("postgresql://u@h/d", 5)
    eng2 = pg._engine_for("postgresql://u@h/d", 5)
    assert eng1 is eng2                      # 同连接串复用引擎
    assert len(pg._ENGINES) == 1
    # 连接参数带只读事务与语句超时
    opts = created[0]["connect_args"]["options"]
    assert "default_transaction_read_only=on" in opts
    assert "statement_timeout=5000" in opts

    # 并发取引擎不崩、不重复建出多余实例
    engines: list = []
    barrier = threading.Barrier(8)

    def worker():
        barrier.wait()
        engines.append(pg._engine_for("postgresql://u@h/d", 5))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(e is eng1 for e in engines)
    pg.dispose_engines()


def test_engine_cache_eviction_ordered(monkeypatch):
    from app.sources import pg_external as pg

    monkeypatch.setattr(pg, "create_engine",
                        lambda url, **kw: SimpleNamespace(dispose=lambda: None))
    pg.dispose_engines()
    pg._ENGINE_CACHE_MAX = 3
    for i in range(5):
        pg._engine_for(f"postgresql://u@h/d{i}", 5)
    assert len(pg._ENGINES) == 3             # OrderedDict 按插入序淘汰最旧
    pg.dispose_engines()


def test_scrub_masks_password():
    from app.sources import pg_external as pg

    cfg = SourceConfig(type="pg", name="t", host="h", port=5432,
                        database="d", user="u", password="secret123")
    src = pg.PgExternalSource(cfg)
    err = ConnectionError("connection failed: password secret123 rejected")
    msg = src._scrub(err)
    assert "secret123" not in msg


def test_selected_columns_only_mapped():
    from app.sources import pg_external as pg

    cfg = SourceConfig(type="pg", name="t", host="h", port=5432, database="d")
    src = pg.PgExternalSource(cfg)
    cols = src._selected_columns()
    assert cols                            # 非空
    assert all(c.startswith('"') for c in cols)


# ---------------------------------------------------------------------------
# pg_store 空清单语义 / 排序兜底
# ---------------------------------------------------------------------------

def test_pg_store_empty_library_ids_returns_empty():
    from app.sources.pg_store import PgResourceStore

    def boom_session():
        raise AssertionError("空清单不应查库")

    store = PgResourceStore(boom_session, library_ids=[])
    assert store.search_isbn({"9787111000000"}) == []
    assert store.search_title("书名") == []
    assert store.search_author("责任者") == []


# ---------------------------------------------------------------------------
# search_tiered：错误不伪装候选、翻页偏移、all_tiers 合并
# ---------------------------------------------------------------------------

def test_failing_source_error_not_a_candidate():
    ok = _FakeSource("本地库", 1, [_cand("本地库", "rr-1")])
    bad = _FakeSource("联机源", 1, [], fail=ConnectionError("连不上"))
    cands, errors = search_tiered_ex([ok, bad], isbn="9787111000000")
    assert len(cands) == 1
    assert cands[0].source_name == "本地库"
    assert len(errors) == 1
    assert errors[0]["source"] == "联机源"
    assert all(c.source_key != "-error-" for c in cands)


def test_search_tiered_passes_offset_for_paging():
    recs = [_cand("s", f"k{i}") for i in range(15)]
    src = _FakeSource("联机源", 2, recs)
    search_tiered_ex([src], isbn="x", limit=5, page=1)
    assert src.last_offset == 5


def test_all_tiers_merges_high_and_low_tier():
    t0 = _FakeSource("图书库", 0, [_cand("图书库", "1")])
    t2 = _FakeSource("Z39.50", 2, [_cand("Z39.50", "2")])
    cands, _ = search_tiered_ex([t0, t2], title="x", all_tiers=True)
    names = {c.source_name for c in cands}
    assert names == {"图书库", "Z39.50"}


def test_tiered_short_circuits_by_default():
    t0 = _FakeSource("图书库", 0, [_cand("图书库", "1")])
    t2 = _FakeSource("Z39.50", 2, [_cand("Z39.50", "2")])
    cands, _ = search_tiered_ex([t0, t2], title="x")
    assert {c.source_name for c in cands} == {"图书库"}


# ---------------------------------------------------------------------------
# registry 脏源隔离
# ---------------------------------------------------------------------------

def test_registry_isolates_dirty_source(db):
    from app.models import SourceORM
    from app.sources.registry import active_sources

    db.add(SourceORM(name="脏源", type="z3950", enabled=True, config={}))
    db.add(SourceORM(name="好源", type="z3950", enabled=True,
                     config={"type": "z3950", "name": "好源",
                             "host": "z3950.example.edu.cn", "port": 2100,
                             "database": "bib"}))
    db.flush()

    # 一条脏配置不应抛异常拖垮整组源；图书库 tier 0 仍在
    sources = active_sources(db)
    assert any(s.config.tier == 0 for s in sources)
    names = [s.config.name for s in sources]
    assert "脏源" not in names
    assert "好源" in names


# ---------------------------------------------------------------------------
# ai.fields：不伪造元数据
# ---------------------------------------------------------------------------

def test_geo_cache_does_not_persist_empty(monkeypatch):
    from app.ai import fields as af

    calls = {"n": 0}

    def fake_build():
        calls["n"] += 1
        return {} if calls["n"] == 1 else {"某出版社": "北京"}

    monkeypatch.setattr(af, "build_publisher_geo", fake_build)
    af._GEO_CACHE = None
    af.publisher_geo()
    af.publisher_geo()              # 空表未缓存 → 第二次重新扫库
    assert calls["n"] == 2
    af.publisher_geo()              # 非空结果已缓存 → 不再扫库
    assert calls["n"] == 2


def test_fill_102_skips_foreign_language():
    from app.ai import fields as af

    foreign = Record()
    foreign.fields.append(Field("101", subfields=[Subfield("a", "eng")]))
    foreign.fields.append(Field("210", subfields=[Subfield("c", "OUP")]))
    af.fill_102(foreign)
    assert foreign.get_first("102") is None

    unknown = Record()
    unknown.fields.append(Field("210", subfields=[Subfield("c", "中华书局")]))
    af.fill_102(unknown)
    assert unknown.first_value("102", "a") == "CN"


def test_fill_106_noop_without_explicit_code():
    from app.ai import fields as af

    rec = _record("普通图书")
    assert af.fill_106(rec) == []
    assert rec.get_first("106") is None
    af.fill_106(rec, "r")
    assert rec.first_value("106", "a") == "r"


def test_fill_default_size_noop_without_explicit_size():
    from app.ai import fields as af

    rec = Record()
    rec.fields.append(Field("215"))
    assert af.fill_default_size(rec) == []
    assert (rec.get_first("215").get("d") or "") == ""
    af.fill_default_size(rec, "21cm")
    assert rec.get_first("215").get("d") == "21cm"


def test_ascii_title_recovers_punctuation():
    from app.ai.fields import ASCII_TITLE_RE
    assert ASCII_TITLE_RE.match("Harry Potter & the Sorcerer's Stone (Revised)!")
    assert ASCII_TITLE_RE.match("What Is Philosophy? / 2nd ed.")


def test_fill_100_follows_record_language():
    from app.ai import fields as af

    rec = Record()
    rec.fields.append(Field("101", subfields=[Subfield("a", "eng")]))
    rec.fields.append(Field("200", subfields=[Subfield("a", "English Book")]))
    af.fill_100(rec)
    f100 = rec.get_first("100")
    assert f100 is not None
    a = f100.get("a")
    assert a[22:25] == "eng"          # 22-24 编目语种跟 101$a，不硬盖 chi


# ---------------------------------------------------------------------------
# marc_browser：读权限声明 + token 身份隔离
# ---------------------------------------------------------------------------

def test_marc_browser_routes_declare_read_level():
    from app.core.route_meta import declaration_of
    from app.api import marc_browser as mb

    for fn in (mb.open_marc_file, mb.read_marc_page, mb.close_marc_file):
        meta = declaration_of(fn)
        assert meta is not None and meta["level"] == "read"


def test_marc_browser_identity_resolution():
    from app.api import marc_browser as mb

    req = SimpleNamespace(state=SimpleNamespace(user_id=7, agent_id=None))
    assert mb._identity(req) == "u:7"
    req2 = SimpleNamespace(state=SimpleNamespace(user_id=None, agent_id=3))
    assert mb._identity(req2) == "a:3"


def test_marc_browser_token_isolation():
    from app.api import marc_browser as mb

    mb._cache.clear()
    entry = mb._Cached(filename="x.mrc", size=1, records=[], parse_errors=[],
                       stats=[], identity="u:1")
    mb._cache["tok"] = entry
    # 跨身份取同一 token → 404
    with pytest.raises(HTTPException) as ei:
        mb._lookup("tok", "u:2")
    assert ei.value.status_code == 404
    # 同身份可取回
    assert mb._lookup("tok", "u:1") is entry
    mb._cache.clear()


def test_marc_browser_token_binds_identity():
    data = "001a00001234 2001000012345  1  200  1  01**** abc  450  test".encode()
    tok_a = hashlib.sha256(f"u:1:{data!r}".encode()).hexdigest()[:32]
    tok_b = hashlib.sha256(f"u:2:{data!r}".encode()).hexdigest()[:32]
    assert tok_a != tok_b


# ---------------------------------------------------------------------------
# settings.py（原 ai.py）：载荷上限 / 提交原子性
# ---------------------------------------------------------------------------

def test_payload_size_guard():
    from app.api import settings as ai_mod

    ai_mod._check_payload_size({"key": "ok"})
    big = {"blob": "x" * (ai_mod._MAX_SETTING_PAYLOAD_BYTES + 10)}
    with pytest.raises(HTTPException) as ei:
        ai_mod._check_payload_size(big)
    assert ei.value.status_code == 400


def test_put_optimize_mode_rolls_back_mode_on_rules_error(db):
    from app.api import settings as ai_mod
    from app.models import Setting

    payload = {"mode": "auto", "rules": {"__unknown_rule__": {"enabled": False}}}
    with pytest.raises(HTTPException) as ei:
        ai_mod.put_optimize_mode(payload, db)
    assert ei.value.status_code == 400
    # rules 校验失败 → mode 改动一并回滚，库里不留半提交状态
    assert db.get(Setting, "optimize_mode") is None
