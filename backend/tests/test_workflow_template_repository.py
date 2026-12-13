"""工作流模板仓储测试。"""

import pytest

from app.repositories.workflow_template_repository import (
    WorkflowTemplateRepository,
    WorkflowTemplateVersionExists,
)


def _record(version: str = "1.0.0", **overrides) -> dict:
    """构造一条模板记录。

    Args:
        version: 模板版本。
        **overrides: 覆盖的字段。

    Returns:
        模板记录字典。
    """
    record = {
        "template_id": "tpl_demo",
        "template_version": version,
        "name": "演示流程",
        "device_key": "nmr_2278",
        "access_type": "api",
        "source": "web",
        "status": "published",
        "workflow": {"steps": [{"step_id": "step-1"}]},
        "published_at": "2026-12-11T00:00:00+00:00",
    }
    record.update(overrides)
    return record


def test_insert_and_get(fake_database) -> None:
    """存进去的记录能按模板 ID 加版本取回，且不带 _id。"""
    repository = WorkflowTemplateRepository(fake_database)

    repository.insert(_record())
    stored = repository.get("tpl_demo", "1.0.0")

    assert stored is not None
    assert stored["name"] == "演示流程"
    assert "_id" not in stored
    assert repository.get("tpl_demo", "2.0.0") is None


def test_insert_rejects_duplicate_version(fake_database) -> None:
    """同一模板 ID 加版本不能存两次，原有记录不被覆盖。"""
    repository = WorkflowTemplateRepository(fake_database)
    repository.insert(_record())

    with pytest.raises(WorkflowTemplateVersionExists):
        repository.insert(_record(name="另一个"))

    assert repository.get("tpl_demo", "1.0.0")["name"] == "演示流程"


def test_list_filters_by_keyword_and_device(fake_database) -> None:
    """列表按发布时间倒序，可按设备和关键字过滤。"""
    repository = WorkflowTemplateRepository(fake_database)
    repository.insert(_record("1.0.0", name="GPC 流程", device_key="gpc_2278", published_at="2026-12-11T01:00:00+00:00"))
    repository.insert(_record("1.1.0", name="GPC 流程", device_key="gpc_2278", published_at="2026-12-11T02:00:00+00:00"))
    repository.insert(_record("1.0.0", template_id="tpl_nmr", name="NMR 流程", device_key="nmr_2278", published_at="2026-12-11T03:00:00+00:00"))

    gpc = repository.list(device_key="gpc_2278")
    assert [item["template_version"] for item in gpc] == ["1.1.0", "1.0.0"]

    searched = repository.list(keyword="nmr")
    assert [item["template_id"] for item in searched] == ["tpl_nmr"]

    assert repository.list(keyword="不存在的名字") == []


def test_delete_removes_only_matching_version(fake_database) -> None:
    """删除只影响指定的版本。"""
    repository = WorkflowTemplateRepository(fake_database)
    repository.insert(_record("1.0.0"))
    repository.insert(_record("1.1.0"))

    assert repository.delete("tpl_demo", "1.0.0") is True
    assert repository.delete("tpl_demo", "1.0.0") is False
    assert repository.get("tpl_demo", "1.1.0") is not None
