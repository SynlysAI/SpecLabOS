import React from "react";
import ReactDOM from "react-dom/client";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import dayjs from "dayjs";
import "dayjs/locale/zh-cn";
import { RouterProvider } from "react-router-dom";

import { AuthProvider } from "./auth/AuthContext";
import App from "./App";
import { router } from "./router";
import "./styles/global.css";

// 组件库与日期统一用中文：弹窗、气泡确认的默认按钮等不再出现英文
dayjs.locale("zh-cn");

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ConfigProvider
      locale={zhCN}
      theme={{
        token: {
          colorPrimary: "#1f5eff",
          borderRadius: 10,
          colorBgLayout: "#edf2f7",
          colorText: "#1f2937",
          fontFamily: '"Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif'
        }
      }}
    >
      <App>
        <AuthProvider>
          <RouterProvider router={router} />
        </AuthProvider>
      </App>
    </ConfigProvider>
  </React.StrictMode>
);
