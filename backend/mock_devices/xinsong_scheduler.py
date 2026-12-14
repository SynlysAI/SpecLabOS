"""中科新松调度系统的模拟服务：联调 AGV 转运用，不连真实小车。

收到 task_add 后按“到取料点 → 请求放行 → 比对货物 → 取料完成 → 到放料点 → … → 放料完成”
的顺序回调平台，每一步之间隔几秒；收到 task_delete 后回调 task_cancel。请求与响应的字段
与真实接口文档一致，平台那边不用改任何代码。

启动（在 backend 目录下）：

    conda run -n SpecLabOS python -m mock_devices.xinsong_scheduler --port 9999 \\
        --callback http://127.0.0.1:8010/api/agv/callbacks/lab_a

子任务里把 target 写成 999999 可以模拟调度系统拒单，用来验证失败分支。
"""

import argparse
import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests

logger = logging.getLogger("xinsong-scheduler")

# 每一步之间的间隔（秒），用 --interval 调整
STEP_INTERVAL_SECONDS = 2.0
# 回调平台时每一步的接口名，按执行顺序
LEG_CALLBACKS = ("task_arrive_target", "robot_permiss_start_action", "check_cargo_rfid", "task_finish")
# 写这个点位编号表示模拟拒单
REJECT_TARGET = 999999


class FakeSchedulerState:
    """模拟调度系统里的任务表与回调地址。"""

    def __init__(self, callback_base: str, interval: float) -> None:
        """初始化任务表。

        Args:
            callback_base: 平台回调地址的前缀，形如 http://主机:端口/api/agv/callbacks/工站群。
            interval: 每一步之间的间隔（秒）。
        """
        self.callback_base = callback_base.rstrip("/")
        self.interval = interval
        self.lock = threading.Lock()
        # 子任务编号 → {"agv": 小车编号, "finished": 是否完成, "canceled": 是否已删除}
        self.sub_tasks: dict[str, dict] = {}


def _post_callback(state: FakeSchedulerState, action: str, payload: dict) -> None:
    """向平台发一次回调，并打印平台的响应。

    Args:
        state: 调度系统状态。
        action: 回调接口名。
        payload: 请求体。
    """
    url = f"{state.callback_base}/{action}"
    try:
        response = requests.post(url, json=payload, timeout=5)
        logger.info("回调 %s -> %s %s", action, response.status_code, response.text)
    except requests.exceptions.RequestException as exc:
        logger.warning("回调 %s 失败：%s", action, exc)


def _play_transport(state: FakeSchedulerState, sub_tasks: list[dict]) -> None:
    """按顺序推进一次转运的各个子任务，每一步都回调平台。

    Args:
        state: 调度系统状态。
        sub_tasks: 一次 task_add 里的子任务列表。
    """
    for index, sub_task in enumerate(sub_tasks):
        serial = str(sub_task.get("task_serial") or "")
        agv = str(sub_task.get("AGV_serial") or "")
        for step, action in enumerate(LEG_CALLBACKS):
            if step:
                time.sleep(state.interval)
            with state.lock:
                record = state.sub_tasks.get(serial)
                if record is None or record["canceled"]:
                    logger.info("子任务 %s 已删除，停止推进", serial)
                    return
            if action == "task_arrive_target":
                _post_callback(state, action, {"AGV_serial": agv, "target": sub_task.get("target"), "task_serial": serial})
            elif action == "robot_permiss_start_action":
                _post_callback(state, action, {"AGV_serial": agv, "task_serial": serial})
            elif action == "check_cargo_rfid":
                _post_callback(state, action, {"AGV_serial": agv, "task_serial": serial, "u_load_pos": "1"})
            else:
                with state.lock:
                    if record is not None:
                        record["finished"] = True
                _post_callback(
                    state,
                    action,
                    {
                        "AGV_serial": agv,
                        "task_serial": serial,
                        "finish_type": 1,
                        "walk_time_cost": state.interval,
                        "waiting_time_cost": 0,
                        "cargo_action_time_cost": 0.5,
                    },
                )
        if index < len(sub_tasks) - 1:
            time.sleep(state.interval)


def _handle_task_add(state: FakeSchedulerState, payload: dict) -> dict:
    """受理一次任务下发，校验后起线程推进。

    Args:
        state: 调度系统状态。
        payload: 请求体。

    Returns:
        响应体。
    """
    sub_tasks = payload.get("sub_task") or []
    if int(payload.get("bulk_task_count") or 0) != len(sub_tasks):
        return {"ErrMsg": "bulk_task_count 与 sub_task 数量不一致", "Result": "false"}
    if any(item.get("target") == REJECT_TARGET for item in sub_tasks):
        return {"ErrMsg": "点位不存在", "Result": "false"}
    with state.lock:
        for item in sub_tasks:
            state.sub_tasks[str(item.get("task_serial"))] = {
                "agv": str(item.get("AGV_serial") or ""),
                "finished": False,
                "canceled": False,
            }
    threading.Thread(target=_play_transport, args=(state, sub_tasks), daemon=True).start()
    return {"ErrMsg": "", "Result": "true"}


def _handle_task_delete(state: FakeSchedulerState, payload: dict) -> dict:
    """删除任务：把还没结束的子任务标为已删除，并回调 task_cancel。

    Args:
        state: 调度系统状态。
        payload: 请求体。

    Returns:
        响应体。
    """
    canceled = []
    with state.lock:
        for item in payload.get("sub_task") or []:
            serial = str(item.get("task_serial") or "")
            record = state.sub_tasks.get(serial)
            if record is not None and not record["finished"]:
                record["canceled"] = True
                canceled.append({"AGV_serial": record["agv"], "task_serial": serial})
    if canceled:
        threading.Thread(
            target=_post_callback,
            args=(state, "task_cancel", {"delete_task_count": len(canceled), "sub_tasks": canceled}),
            daemon=True,
        ).start()
    return {"ErrMsg": "", "Result": "true", "data": {}}


class _SchedulerHandler(BaseHTTPRequestHandler):
    """模拟调度系统的请求处理。"""

    def do_POST(self) -> None:
        """按路径分派任务下发与任务删除，其余路径返回 404。"""
        state: FakeSchedulerState = self.server.scheduler_state
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw) if raw else {}
        except ValueError:
            payload = {}
        logger.info("收到 %s %s", self.path, json.dumps(payload, ensure_ascii=False))
        if self.path.endswith("/task_add"):
            body = _handle_task_add(state, payload)
        elif self.path.endswith("/task_delete"):
            body = _handle_task_delete(state, payload)
        else:
            body = {"ErrMsg": f"没有这个接口：{self.path}", "Result": "false"}
        self._respond(body)

    def log_message(self, format: str, *args) -> None:
        """不往输出里打访问日志，业务日志由各处理函数自己打。"""

    def _respond(self, body: dict) -> None:
        """写回 JSON 响应。

        Args:
            body: 响应体。
        """
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main() -> None:
    """解析参数并启动模拟调度系统。"""
    parser = argparse.ArgumentParser(description="中科新松调度系统模拟服务")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址")
    parser.add_argument("--port", type=int, default=9999, help="监听端口，真实调度系统默认 9999")
    parser.add_argument("--callback", required=True, help="平台回调地址前缀，如 http://127.0.0.1:8010/api/agv/callbacks/lab_a")
    parser.add_argument("--interval", type=float, default=STEP_INTERVAL_SECONDS, help="每一步之间的间隔（秒）")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    server = ThreadingHTTPServer((args.host, args.port), _SchedulerHandler)
    server.scheduler_state = FakeSchedulerState(args.callback, args.interval)
    logger.info("模拟调度系统已启动：http://%s:%s  回调地址：%s", args.host, args.port, args.callback)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
