"""工具领域模型的单元测试。"""

from typing import Literal, cast

import pytest
from pydantic import BaseModel, Field, ValidationError

from localpilot.tools.models import (
    ToolArguments,
    ToolCall,
    ToolDefinition,
    ToolError,
    ToolErrorCode,
    ToolResult,
    ToolRisk,
)


class SearchArguments(ToolArguments):
    """测试用的文件搜索参数。"""

    root_id: Literal["workspace"]
    query: str = Field(min_length=1, max_length=128)


def test_tool_arguments_use_strict_validation_and_reject_extra_fields() -> None:
    """工具参数既不能隐式转换类型，也不能接收未声明字段。"""

    with pytest.raises(ValidationError):
        SearchArguments.model_validate(
            {"root_id": "workspace", "query": 123},
        )

    with pytest.raises(ValidationError):
        SearchArguments.model_validate(
            {
                "root_id": "workspace",
                "query": "report",
                "overwrite": True,
            },
        )


def test_tool_arguments_schema_disallows_additional_properties() -> None:
    """生成给模型的 JSON Schema 也必须表达同样的参数边界。"""

    schema = SearchArguments.model_json_schema()

    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"root_id", "query"}


def test_tool_definition_exposes_argument_schema() -> None:
    """工具定义负责把内部参数模型转换为模型可理解的 JSON Schema。"""

    definition = ToolDefinition(
        name=" search_files ",
        description=" 在授权目录中按文件名搜索文件。 ",
        risk=ToolRisk.READ_ONLY,
        arguments_model=SearchArguments,
    )

    assert definition.name == "search_files"
    assert definition.description == "在授权目录中按文件名搜索文件。"
    parameters_schema = definition.parameters_schema()
    assert parameters_schema["type"] == "object"
    assert parameters_schema["additionalProperties"] is False


@pytest.mark.parametrize(
    "name",
    ["SearchFiles", "search-files", "1search", ""],
)
def test_tool_definition_rejects_invalid_names(name: str) -> None:
    """工具名使用稳定的 lower_snake_case，避免不同模型产生歧义。"""

    with pytest.raises(ValueError):
        ToolDefinition(
            name=name,
            description="测试工具。",
            risk=ToolRisk.READ_ONLY,
            arguments_model=SearchArguments,
        )


def test_tool_definition_requires_tool_arguments_subclass() -> None:
    """工具参数必须继承统一基类，才能继承严格校验策略。"""

    class LooseArguments(BaseModel):
        query: str

    with pytest.raises(TypeError):
        ToolDefinition(
            name="search_files",
            description="测试工具。",
            risk=ToolRisk.READ_ONLY,
            arguments_model=cast(type[ToolArguments], LooseArguments),
        )


def test_tool_call_copies_top_level_arguments() -> None:
    """调用对象创建后不应被外部字典的后续修改影响。"""

    arguments = {"root_id": "workspace", "query": "report"}
    call = ToolCall(
        call_id="call-1",
        name="search_files",
        arguments=arguments,
    )

    arguments["query"] = "changed"

    assert call.arguments["query"] == "report"


def test_tool_result_must_contain_exactly_one_outcome() -> None:
    """工具结果只能是成功数据或结构化错误，不能同时存在或同时缺失。"""

    error = ToolError(
        code=ToolErrorCode.FILE_NOT_FOUND,
        message="文件不存在。",
    )

    with pytest.raises(ValueError):
        ToolResult(call_id="call-1", tool_name="read_file")

    with pytest.raises(ValueError):
        ToolResult(
            call_id="call-1",
            tool_name="read_file",
            data={"content": "hello"},
            error=error,
        )


def test_tool_result_factory_methods_create_stable_outcomes() -> None:
    """工厂方法让具体工具不必重复组装成功与失败结果。"""

    success = ToolResult.succeeded(
        call_id="call-1",
        tool_name="search_files",
        data={"matches": []},
    )
    failure = ToolResult.failed(
        call_id="call-2",
        tool_name="read_file",
        code=ToolErrorCode.FILE_TOO_LARGE,
        message="文件超过读取上限。",
    )

    assert success.ok is True
    assert success.data == {"matches": []}
    assert success.error is None

    assert failure.ok is False
    assert failure.data is None
    assert failure.error == ToolError(
        code=ToolErrorCode.FILE_TOO_LARGE,
        message="文件超过读取上限。",
    )
