from __future__ import annotations

from app.search.browser import _looks_like_blocked_page


def test_browser_detects_login_captcha_and_frequency_pages() -> None:
    assert _looks_like_blocked_page(
        "PC频控页 - 京东商城",
        "https://pc-frequent-pro.pf.jd.com/?from=pc_item&reason=403",
        "访问受限",
    )
    assert _looks_like_blocked_page(
        "登录",
        "https://login.taobao.com/havanaone/login/login.htm?bizScene=item",
        "请登录后查看",
    )
    assert _looks_like_blocked_page(
        "安全验证码-独立验证",
        "https://www.baidu.com/s?wd=test",
        "请输入验证码",
    )


def test_browser_accepts_normal_product_content() -> None:
    assert not _looks_like_blocked_page(
        "Apple iPhone 17 价格",
        "https://item.m.jd.com/product/100278222276.html",
        "¥5999.00 " * 200,
    )
