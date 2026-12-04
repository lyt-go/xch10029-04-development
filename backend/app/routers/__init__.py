"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import rain_alert, resource

# 雨量警戒固定路径必须在通用动态 /api/{module} 之前注册。
ROUTERS = [rain_alert, resource]
