"""LocalPilot 包基础结构测试。"""

import localpilot


def test_package_is_importable() -> None:
    """测试环境应能导入 src 布局下的应用包。"""
    assert localpilot.__name__ == "localpilot"
