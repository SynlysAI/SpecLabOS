"""OpenEVA(plane) 账号登录验证与临时账号管理。

plane 没有面向服务端的 JSON 密码校验接口，``/auth/sign-in/`` 是浏览器 302 流程，
因此这里用同一个 cookie jar 走三步：取 CSRF token → 提交登录表单（不跟随重定向）
→ 读取 ``/api/users/me/``。验证通过后按 plane 身份稳定标识在 AI4MS 用户库里
查找或创建临时账号，再签发 SpecLabOS 自己的令牌。
"""

import hashlib
import re
import secrets
from urllib.parse import parse_qs, urlparse

import requests

from app.core.config import get_settings
from app.repositories.identity_repository import UserRepository

# 复用统一认证的密钥校验、密码哈希与登录响应结构，
# 保证 plane 登录返回体与 /api/v1/auth/login 完全一致。
from app.services.auth_service import (
    _ensure_auth_secret,
    _hash_password,
    _serialize_login_result,
)

# 外部身份提供方标记，写入用户文档的 external_provider 字段
PLANE_PROVIDER = "plane"

# plane 登录表单成功或失败都走跳转，这里只接受重定向状态码
_REDIRECT_STATUS = frozenset({301, 302, 303, 307, 308})

# plane 跳转地址里的 error_code 到 (HTTP 状态码, 提示文案) 的映射
_ERROR_CODE_MAP = {
    "5900": (429, "尝试过于频繁，请稍后再试"),
    "5000": (503, "OpenEVA 实例未完成初始化"),
    "5018": (403, "OpenEVA 已禁用密码登录"),
    "5019": (401, "账号已禁用"),
}

# 未识别错误码与凭证为空时的兜底提示
_DEFAULT_AUTH_ERROR = (401, "邮箱或密码错误")

# plane 定制会话 cookie 名，兼容原生 Django 会话 cookie 名
_SESSION_COOKIE_NAMES = ("session-id", "sessionid")

# 用户名候选里允许保留的字符
_UNSAFE_USERNAME_CHARS = re.compile(r"[^0-9A-Za-z._-]")


class PlaneAuthError(Exception):
    """OpenEVA 账号登录业务异常。"""

    def __init__(self, status_code: int, message: str) -> None:
        """初始化异常。

        Args:
            status_code: 需要返回给调用方的 HTTP 状态码。
            message: 返回给调用方的提示文案。
        """
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _resolve_auth_base_url() -> str:
    """解析 plane 登录验证地址。

    Returns:
        去掉末尾斜杠的 plane 登录验证地址。

    Raises:
        PlaneAuthError: 未配置任何 plane 地址。
    """
    plane_settings = get_settings().plane
    base_url = (plane_settings.auth_base_url or plane_settings.base_url or "").strip()
    if not base_url:
        raise PlaneAuthError(503, "OpenEVA 账号登录未配置")
    return base_url.rstrip("/")


def _login_timeout() -> float:
    """计算登录链路超时时间。

    Returns:
        登录链路超时秒数，登录要跑高迭代哈希和两次跳转，至少 10 秒。
    """
    return max(10.0, float(get_settings().plane.request_timeout_seconds))


def _extract_error_code(location: str) -> str:
    """从跳转地址查询串中提取 plane 错误码。

    Args:
        location: 响应头里的 Location 地址。

    Returns:
        错误码字符串，没有时返回空串。
    """
    if not location:
        return ""
    values = parse_qs(urlparse(location).query).get("error_code") or []
    return values[0].strip() if values else ""


def _has_session_cookie(session: requests.Session) -> bool:
    """判断是否拿到了 plane 会话 cookie。

    Args:
        session: 贯穿登录流程的请求会话。

    Returns:
        拿到会话 cookie 时返回 True。
    """
    names = {cookie.name for cookie in session.cookies}
    return any(name in names for name in _SESSION_COOKIE_NAMES)


def _fetch_csrf_token(session: requests.Session, base_url: str, timeout: float) -> str:
    """获取 plane 登录表单所需的 CSRF token。

    Args:
        session: 贯穿登录流程的请求会话。
        base_url: plane 登录验证地址。
        timeout: 请求超时秒数。

    Returns:
        CSRF token 字符串。

    Raises:
        PlaneAuthError: plane 响应异常或未返回 token。
    """
    response = session.get(f"{base_url}/auth/get-csrf-token/", timeout=timeout)
    if response.status_code >= 400:
        raise PlaneAuthError(502, "OpenEVA 登录响应异常")
    try:
        token = str(response.json().get("csrf_token") or "").strip()
    except ValueError as exc:
        raise PlaneAuthError(502, "OpenEVA 登录响应异常") from exc
    if not token:
        raise PlaneAuthError(502, "OpenEVA 登录响应异常")
    return token


def _submit_sign_in(
    session: requests.Session,
    base_url: str,
    csrf_token: str,
    email: str,
    password: str,
    timeout: float,
) -> None:
    """提交 plane 登录表单并判定密码是否正确。

    Args:
        session: 贯穿登录流程的请求会话。
        base_url: plane 登录验证地址。
        csrf_token: 登录表单 CSRF token。
        email: OpenEVA 账号邮箱。
        password: OpenEVA 账号明文密码。
        timeout: 请求超时秒数。

    Raises:
        PlaneAuthError: 凭证错误、账号被禁用、限流或 plane 响应异常。
    """
    response = session.post(
        f"{base_url}/auth/sign-in/",
        data={"email": email, "password": password},
        headers={"X-CSRFToken": csrf_token, "Referer": f"{base_url}/"},
        timeout=timeout,
        allow_redirects=False,
    )
    if response.status_code not in _REDIRECT_STATUS:
        raise PlaneAuthError(502, "OpenEVA 登录响应异常")

    error_code = _extract_error_code(response.headers.get("Location", ""))
    if error_code:
        status_code, message = _ERROR_CODE_MAP.get(error_code, _DEFAULT_AUTH_ERROR)
        raise PlaneAuthError(status_code, message)
    if not _has_session_cookie(session):
        raise PlaneAuthError(502, "OpenEVA 登录响应异常")


def _fetch_plane_user(session: requests.Session, base_url: str, timeout: float) -> dict:
    """读取 plane 当前登录用户身份。

    Args:
        session: 已持有 plane 会话 cookie 的请求会话。
        base_url: plane 登录验证地址。
        timeout: 请求超时秒数。

    Returns:
        plane 用户信息字典，包含 id、email、display_name。

    Raises:
        PlaneAuthError: plane 响应异常或缺少用户 ID。
    """
    response = session.get(f"{base_url}/api/users/me/", timeout=timeout)
    if response.status_code >= 400:
        raise PlaneAuthError(502, "OpenEVA 用户信息读取失败")
    try:
        payload = response.json()
    except ValueError as exc:
        raise PlaneAuthError(502, "OpenEVA 用户信息读取失败") from exc
    if not isinstance(payload, dict) or not str(payload.get("id") or "").strip():
        raise PlaneAuthError(502, "OpenEVA 用户信息读取失败")
    return {
        "id": str(payload.get("id")).strip(),
        "email": str(payload.get("email") or "").strip(),
        "display_name": str(payload.get("display_name") or "").strip(),
    }


def verify_plane_credentials(email: str, password: str) -> dict:
    """向 OpenEVA(plane) 验证邮箱密码并读取用户身份。

    Args:
        email: OpenEVA 账号邮箱。
        password: OpenEVA 账号明文密码。

    Returns:
        plane 用户信息字典，包含 id、email、display_name。

    Raises:
        PlaneAuthError: 未配置地址、plane 不可达、响应异常或凭证错误。
    """
    if not (email or "").strip() or not password:
        raise PlaneAuthError(*_DEFAULT_AUTH_ERROR)

    base_url = _resolve_auth_base_url()
    timeout = _login_timeout()
    session = requests.Session()
    try:
        csrf_token = _fetch_csrf_token(session, base_url, timeout)
        _submit_sign_in(session, base_url, csrf_token, email.strip(), password, timeout)
        return _fetch_plane_user(session, base_url, timeout)
    except requests.RequestException as exc:
        raise PlaneAuthError(502, "OpenEVA 服务不可用") from exc
    finally:
        session.close()


def _sanitize_ascii_username(display_name: str) -> str:
    """提取显示名里的 ASCII 可读字符作为用户名候选。

    Args:
        display_name: plane 用户显示名。

    Returns:
        仅含数字、字母、点、下划线与连字符的候选用户名，取不到时返回空串。
    """
    candidate = _UNSAFE_USERNAME_CHARS.sub("", display_name or "")
    return candidate.strip("._-")[:32]


def _build_username_candidates(display_name: str, plane_user_id: str) -> list[str]:
    """生成临时账号用户名候选列表。

    Args:
        display_name: plane 用户显示名。
        plane_user_id: plane 用户稳定标识。

    Returns:
        按优先级排列的用户名候选列表：基础名、带身份摘要后缀、带序号后缀。
    """
    base = _sanitize_ascii_username(display_name)
    if not base:
        raw_name = (display_name or "").strip()
        base = f"plane_{raw_name[:32]}" if raw_name else f"plane_{plane_user_id[:12]}"
    if not base:
        base = "plane_user"

    suffix = hashlib.sha256(plane_user_id.encode("utf-8")).hexdigest()[:6]
    candidates = [base, f"{base}_{suffix}"]
    candidates.extend(f"{base}_{suffix}-{index}" for index in range(2, 20))
    return candidates


def _ensure_usable_user(user: dict) -> dict:
    """确认已存在的临时账号仍可用。

    Args:
        user: 已存在的用户文档。

    Returns:
        可用的用户文档。

    Raises:
        PlaneAuthError: 账号已被禁用。
    """
    if user.get("status") != "active":
        raise PlaneAuthError(401, "账号已禁用")
    return user


def get_or_create_plane_user(plane_user: dict) -> dict:
    """按 plane 身份获取或创建 SpecLabOS 临时账号。

    只按 plane 用户 ID 查找，不按邮箱匹配已有 AI4MS 账号，避免账号串号。

    Args:
        plane_user: plane 用户信息，含 id、email、display_name。

    Returns:
        可用于签发令牌的用户文档。

    Raises:
        PlaneAuthError: 缺少 plane 用户 ID、临时账号被禁用或用户名无法分配。
    """
    plane_user_id = str(plane_user.get("id") or "").strip()
    if not plane_user_id:
        raise PlaneAuthError(502, "OpenEVA 用户信息读取失败")

    existing = UserRepository.find_by_external(PLANE_PROVIDER, plane_user_id)
    if existing:
        return _ensure_usable_user(existing)

    organization = (get_settings().plane.default_organization or "").strip() or "OpenEVA用户"
    for username in _build_username_candidates(plane_user.get("display_name", ""), plane_user_id):
        try:
            return UserRepository.create(
                username=username,
                # 随机密码，用户无法用密码登录该临时账号
                password_hash=_hash_password(secrets.token_urlsafe(32)),
                role="user",
                organization=organization,
                created_by=None,
                external_provider=PLANE_PROVIDER,
                external_id=plane_user_id,
            )
        except ValueError:
            # 用户名已被占用：可能是并发创建了同一身份，插入失败即无残留，
            # 按外部标识再查一次，仍找不到才换下一个候选名。
            existing = UserRepository.find_by_external(PLANE_PROVIDER, plane_user_id)
            if existing:
                return _ensure_usable_user(existing)
            continue
    raise PlaneAuthError(500, "OpenEVA 临时账号创建失败")


def plane_login(email: str, password: str) -> dict:
    """使用 OpenEVA(plane) 账号邮箱密码登录 SpecLabOS。

    Args:
        email: OpenEVA 账号邮箱。
        password: OpenEVA 账号明文密码。

    Returns:
        与 /api/v1/auth/login 结构一致的登录结果，含 token 与 user。

    Raises:
        AuthConfigurationError: 未配置统一认证密钥。
        PlaneAuthError: 验证失败、plane 不可用或临时账号不可用。
    """
    _ensure_auth_secret()
    plane_user = verify_plane_credentials(email, password)
    user = get_or_create_plane_user(plane_user)
    UserRepository.update_login_time(user["user_id"])
    return _serialize_login_result(user)
