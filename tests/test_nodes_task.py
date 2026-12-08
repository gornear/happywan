import pytest
from nodes import nodes_task


def test_query_task_schema():
    schema = nodes_task.HappyWanQueryTask.define_schema()
    assert schema.node_id == "HappyWan_QueryTask"
    assert schema.category == "api node/HappyWan"
    names = {i.id for i in schema.inputs}
    assert {"api_key_name", "task_id", "timeout", "poll_interval"} <= names


def test_task_list_schema_has_no_outputs():
    schema = nodes_task.HappyWanTaskList.define_schema()
    assert schema.node_id == "HappyWan_TaskList"
    assert schema.outputs == []


def test_raise_if_terminal_passes_succeeded():
    nodes_task.raise_if_terminal({"task_status": "SUCCEEDED"})


def test_raise_if_terminal_passes_running():
    nodes_task.raise_if_terminal({"task_status": "RUNNING"})


def test_raise_if_terminal_raises_on_failed():
    with pytest.raises(nodes_task.TaskTerminalError) as exc:
        nodes_task.raise_if_terminal({"task_status": "FAILED", "code": "InvalidParameter", "message": "bad"})
    assert "InvalidParameter" in str(exc.value)
