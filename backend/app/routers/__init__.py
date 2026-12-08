"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from app.routers import recovery, resource, sentiment_api

# recovery 必须排在 resource 之前：它注册了 /api/{module}/recovery 等两段路径，
# 而 resource 的 /api/{module}/{entry_id} 会把同形路径按整数 id 拦截。
ROUTERS = [recovery, resource, sentiment_api]
