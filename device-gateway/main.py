"""设备网关入口：读取配置并启动 HTTP 服务。

启动方式（配置文件路径可用环境变量 DEVICE_GATEWAY_CONFIG 指定）：
    cd device-gateway && conda run -n SpecLabOS python main.py
"""

import uvicorn

from gateway.app import create_app

app = create_app()


def main() -> None:
    """按配置文件里的监听地址启动网关。"""
    config = app.state.config
    uvicorn.run(app, host=config.server.host, port=config.server.port)


if __name__ == "__main__":
    main()
