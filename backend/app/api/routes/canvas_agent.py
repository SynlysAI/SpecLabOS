"""画布 Agent 编排接口：按自然语言描述生成工作流画布。"""

import logging

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import get_current_user_required
from app.runtime import get_canvas_agent_service
from app.schemas.canvas_agent import (
    CanvasAgentComposeRequest,
    CanvasAgentComposeResponse,
)

router = APIRouter(prefix="/api/canvas-agent", tags=["canvas-agent"])
_logger = logging.getLogger(__name__)


@router.post("/compose", response_model=CanvasAgentComposeResponse)
def compose_canvas(
    payload: CanvasAgentComposeRequest,
    user: dict = Depends(get_current_user_required),
) -> CanvasAgentComposeResponse:
    """根据用户的自然语言描述与当前画布上下文生成工作流画布 JSON。

    Args:
        payload: 画布类型、多轮对话消息、当前画布与画布上下文。
        user: 当前登录用户，由鉴权依赖注入。

    Returns:
        自然语言回复、画布 JSON、步骤摘要与提示。
    """
    try:
        return get_canvas_agent_service().compose(payload)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except RuntimeError as exc:
        _logger.warning("画布 Agent 编排失败: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
