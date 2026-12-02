"""业务路由汇总：专用流程路由先注册，通用资源路由兜底。

seating 路由包含 /api/seating/... 的两级路径，必须先于 resource 的
/api/{module}/{entry_id} 注册，否则会被动态路径匹配并按 entry_id:int 校验拦截。
"""
from __future__ import annotations

from app.routers import resource, seating

ROUTERS = [seating, resource]
