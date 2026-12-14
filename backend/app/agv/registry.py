"""工站群配置表：进程内持有一份，后端启动时读取，测试里可以直接替换。"""

import logging
import os
import threading
from pathlib import Path

from app.agv.config import (
    AUTO_LOAD_ENV,
    StationGroupConfig,
    StationGroupConfigError,
    load_station_groups,
)

logger = logging.getLogger(__name__)


class StationGroupRegistry:
    """工站群配置表。"""

    def __init__(self) -> None:
        """初始化为空表。"""
        self._lock = threading.RLock()
        self._groups: dict[str, StationGroupConfig] = {}
        self._loaded = False

    @property
    def is_loaded(self) -> bool:
        """是否已经读过配置。"""
        with self._lock:
            return self._loaded

    def ensure_loaded(self, path: str | Path | None = None) -> dict[str, StationGroupConfig]:
        """幂等地加载配置；默认路径下没有配置文件时按“没有工站群”处理。

        Args:
            path: 配置文件路径；为 None 时按默认规则查找。

        Returns:
            工站群标识到配置的映射。

        Raises:
            StationGroupConfigError: 配置文件存在但内容不合法。
        """
        with self._lock:
            if self._loaded:
                return dict(self._groups)
            if path is None and os.environ.get(AUTO_LOAD_ENV, "1").strip() == "0":
                self._loaded = True
                return {}
            return self.load(path)

    def load(self, path: str | Path | None = None) -> dict[str, StationGroupConfig]:
        """读取配置并整体替换当前内容。

        默认路径下没有配置文件时清空工站群并记一条提示，不算错误。

        Args:
            path: 配置文件路径；为 None 时按默认规则查找。

        Returns:
            工站群标识到配置的映射。

        Raises:
            StationGroupConfigError: 显式指定的文件不存在，或内容不合法。
        """
        with self._lock:
            try:
                groups = load_station_groups(path)
            except StationGroupConfigError as exc:
                explicit = path is not None or bool(os.environ.get("STATION_GROUPS_CONFIG", "").strip())
                if not explicit and "找不到工站群配置文件" in str(exc):
                    logger.info(
                        "未找到 config/station_groups.yaml，未配置工站群（可从 config/station_groups.example.yaml 复制）"
                    )
                    self._groups = {}
                    self._loaded = True
                    return {}
                raise
            self._groups = dict(groups)
            self._loaded = True
            logger.info(
                "已加载 %s 个工站群：%s",
                len(self._groups),
                ", ".join(self._groups) or "（无）",
            )
            return dict(self._groups)

    def replace(self, groups: dict[str, StationGroupConfig]) -> None:
        """直接替换配置表，测试与后续的页面配置用。

        Args:
            groups: 工站群标识到配置的映射。
        """
        with self._lock:
            self._groups = dict(groups)
            self._loaded = True

    def get(self, group_id: str) -> StationGroupConfig | None:
        """取一个工站群。

        Args:
            group_id: 工站群标识。

        Returns:
            工站群配置；不存在时为 None。
        """
        with self._lock:
            return self._groups.get(group_id)

    def list(self) -> dict[str, StationGroupConfig]:
        """列出全部工站群。

        Returns:
            工站群标识到配置的映射副本。
        """
        with self._lock:
            return dict(self._groups)
