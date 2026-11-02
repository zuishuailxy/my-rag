"""创建 / 重置演示账号

公网部署时 `ALLOW_REGISTRATION=false`，账号必须预建 —— 这就是那个入口。

幂等：已存在则重置密码并确认角色，不会重复建号，可以反复执行。
预建账号不走邮件激活（require_email_verification=False），建完即可登录。

用法（在 backend/ 目录下）：
    PYTHONPATH=. .venv/bin/python scripts/create_demo_user.py \
        --username demo --password 'YOUR_STRONG_PASSWORD'

    # 建管理员
    ... --username admin2 --password '...' --role ROLE_ADMIN

    # 只改已有账号的密码（不建新号）
    ... --username demo --password 'NEW_PASSWORD'
"""

import argparse
import asyncio
import sys

from app.common.roles import RoleCode
from app.db.session import async_session_factory, close_db_engine
from app.schemas.auth import RegisterRequest
from app.services.user import user_service


async def _run(username: str, password: str, role: str, email: str | None, real_name: str | None) -> int:
    async with async_session_factory() as session:
        existing = await user_service.find_by_username(session, username)

        if existing is not None:
            user_id = str(existing.id)
            await user_service.reset_password(session, user_id, password)
            await user_service.assign_role(session, user_id, role)
            print(f"已存在，已重置密码并确认角色: username={username} id={user_id} role={role}")
            return 0

        result = await user_service.register(
            session,
            RegisterRequest(
                username=username,
                password=password,
                email=email,
                real_name=real_name,
            ),
            # 强制关闭邮箱验证：账号是管理员建的，不需要走激活链接
            require_email_verification=False,
        )
        user_id = str(result["userId"])
        # register 默认只授 USER；需要更高权限时追加
        await user_service.assign_role(session, user_id, role)
        print(f"已创建: username={username} id={user_id} role={role}")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="创建或重置演示账号")
    parser.add_argument("--username", required=True, help="登录用户名")
    parser.add_argument("--password", required=True, help="密码（至少 6 位，最多 72 字节）")
    parser.add_argument(
        "--role",
        default=RoleCode.USER.value,
        # 用枚举值做候选：数据库里存的是 ROLE_USER / ROLE_ADMIN / ROLE_REVIEWER，
        # 不是裸的 USER/ADMIN，写错会得到「角色不存在」的 404
        choices=[code.value for code in RoleCode],
        help="附加角色，默认 ROLE_USER",
    )
    parser.add_argument("--email", default=None, help="邮箱（可选）")
    parser.add_argument("--name", dest="real_name", default=None, help="显示名（可选）")
    args = parser.parse_args()

    if len(args.password) < 6:
        print("密码至少 6 位", file=sys.stderr)
        return 2

    async def _main() -> int:
        try:
            return await _run(
                args.username, args.password, args.role, args.email, args.real_name
            )
        finally:
            # 不关 engine 的话脚本会因连接池里的活动连接而挂住不退出
            await close_db_engine()

    return asyncio.run(_main())


if __name__ == "__main__":
    raise SystemExit(main())
