"""注册开关：ALLOW_REGISTRATION=false 时 /auth/register 直接 403。

为什么需要这个开关：register 端点是 @public()，公网部署后任何人可自助建号，
建完就能调 LLM / embedding / rerank —— 烧的是部署者的 API 额度。
上线前必须能一键关掉，且关掉不能只靠「前端隐藏入口」（接口仍可直连）。

这两个用例覆盖的是**门本身**的两个方向，不是业务逻辑：
- 关 → 必须先于任何 DB / 邮件操作拦下（所以 session 传 None 也不该崩）
- 开 → 必须照常往下走（防止把开关写反，把注册永久锁死）
"""

import pytest
from fastapi import HTTPException

from app.api.v1 import auth as auth_module
from app.core.config import settings
from app.schemas.auth import RegisterRequest, RegisterResult


def _dto() -> RegisterRequest:
    return RegisterRequest(username="demo", password="demo123456")


async def test_register_rejected_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", False)

    with pytest.raises(HTTPException) as exc_info:
        # session 传 None：拦截必须发生在碰数据库之前，
        # 否则「关了注册」仍会因 DB 故障返回 500 而不是 403
        await auth_module.register(_dto(), None)  # type: ignore[arg-type]

    assert exc_info.value.status_code == 403
    assert "注册已关闭" in str(exc_info.value.detail)


async def test_register_passes_gate_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", True)

    called: list[str] = []

    async def _fake_register(session: object, dto: RegisterRequest) -> RegisterResult:
        called.append(dto.username)
        return RegisterResult(user_id="1", message="注册成功，请登录")

    monkeypatch.setattr(auth_module.auth_service, "register", _fake_register)

    result = await auth_module.register(_dto(), None)  # type: ignore[arg-type]

    assert called == ["demo"], "开关打开时必须真正走到 service，不能被条件写反"
    assert result.user_id == "1"
