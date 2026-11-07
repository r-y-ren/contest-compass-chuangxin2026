"""B82 防泄漏回归锁（R144/R145 用例承诺兑现——批间门对 I-2/评审 Minor-1）：

断言训练索引与 held-out 清单的集合关系（两 JSON 均入库，无环境依赖）：
① index_b82_train 的 B210 条目 run_id 集合 == held-out 清单 train 20 条；
② held-out 10 条与训练索引全体零交集（防泄漏唯一闸门——索引层无排除语义，
   训练集由显式清单构造）；③ 索引带 schema version 键（首训泄漏事故回归锁：
   缺 version→schema 判损坏→自动重建扫全量→held-out 混入，Ruling 在 batches）。"""
import json
import os

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
_HELD = os.path.join(_REPO, "fn_docs", "实施-B81-heldout清单-20261106.json")
_IDX = os.path.join(_REPO, "fn_work", "dataset", "index_b82_train.json")


def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def test_train_index_b210_equals_heldout_train_list():
    held = _load(_HELD)
    idx = _load(_IDX)
    b210 = {x["run_id"] for x in idx["entries"] if x.get("backend") == "B210Backend"}
    train = {i for _, i in held["train"]}
    assert b210 == train


def test_heldout_disjoint_from_training_index():
    held = _load(_HELD)
    idx = _load(_IDX)
    ids = {x["run_id"] for x in idx["entries"]}
    held_ids = {i for _, i in held["held_out"]}
    assert not (ids & held_ids)


def test_training_index_has_schema_version_key():
    idx = _load(_IDX)
    assert "version" in idx  # 缺失→index_dataset 判损坏→自动重建泄漏（B82 事故）
