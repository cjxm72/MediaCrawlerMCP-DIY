# mcp_adapter.py
import asyncio
import sys
from typing import Any, Dict, List, Optional

import config
from main import main as crawl_main


def _mcp_argv_for_typer(
    platform: str,
    crawler_type: str,
    keywords: Optional[str],
    is_get_comments: bool,
    is_get_sub_comments: bool,
    max_comments_count: Optional[int],
    save_data_option: Optional[str],
    login_type: Optional[str] = None,
    cookies: Optional[str] = None,
    nga_search_fid: Optional[str] = None,
) -> List[str]:
    """
    MCP 在 import 之后修改的 config 会被 cmd_arg.parse_cmd() 用 Typer 默认值覆盖。
    通过构造与 CLI 一致的 argv，让 parse_cmd 把平台、详情 ID、评论开关等写回 config。
    """
    save_opt = (save_data_option or "").strip() or "jsonl"
    kw = (keywords or "").strip()
    lt = (login_type or "").strip() or getattr(config, "LOGIN_TYPE", "qrcode")
    argv: List[str] = [
        "mcp_crawl",
        "--platform",
        platform,
        "--lt",
        lt,
        "--type",
        crawler_type,
        "--save_data_option",
        save_opt,
        "--get_comment",
        "true" if is_get_comments else "false",
        "--get_sub_comment",
        "true" if is_get_sub_comments else "false",
        "--headless",
        "true" if getattr(config, "HEADLESS", False) else "false",
    ]
    ck = (cookies or "").strip()
    if not ck:
        ck = (getattr(config, "COOKIES", None) or "").strip()
    if ck:
        argv.extend(["--cookies", ck])
    if crawler_type == "detail":
        argv.extend(["--specified_id", kw])
        argv.extend(["--keywords", config.KEYWORDS])
    elif crawler_type == "creator":
        argv.extend(["--creator_id", kw])
        argv.extend(["--keywords", config.KEYWORDS])
    else:
        argv.extend(["--keywords", kw or config.KEYWORDS])
    if max_comments_count is not None:
        argv.extend(["--max_comments_count_singlenotes", str(max_comments_count)])
    if platform == "nga":
        fid = (nga_search_fid or "").strip() or getattr(config, "NGA_SEARCH_FID", "-7")
        argv.extend(["--nga_search_fid", str(fid)])
    return argv


async def run_crawl(
    platform: str,
    crawler_type: str,
    keywords: Optional[str] = None,
    max_count: Optional[int] = None,
    is_get_comments: Optional[bool] = False,
    is_get_sub_comments: Optional[bool] = False,
    max_comments_count: Optional[int] = None,
    save_data_option: Optional[str] = None,
    login_type: Optional[str] = None,
    cookies: Optional[str] = None,
    nga_search_fid: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    供 MCP 调用的协程入口：
    - 根据传入参数动态设置 config
    - 调用 main.main()
    - 返回本次爬取到的结构化数据
    """
    if max_count is not None:
        config.CRAWLER_MAX_NOTES_COUNT = max_count

    if save_data_option is not None and save_data_option.strip():
        config.SAVE_DATA_OPTION = save_data_option.strip()

    if nga_search_fid is not None and str(nga_search_fid).strip():
        config.NGA_SEARCH_FID = str(nga_search_fid).strip()

    mcp_argv = _mcp_argv_for_typer(
        platform=platform,
        crawler_type=crawler_type,
        keywords=keywords,
        is_get_comments=bool(is_get_comments),
        is_get_sub_comments=bool(is_get_sub_comments),
        max_comments_count=max_comments_count,
        save_data_option=save_data_option,
        login_type=login_type,
        cookies=cookies,
        nga_search_fid=nga_search_fid,
    )
    old_argv = sys.argv[:]
    sys.argv = mcp_argv
    try:
        result = await crawl_main()
    finally:
        sys.argv = old_argv

    # 统一为 list[dict]，防止 None
    if result is None:
        return []
    if isinstance(result, list):
        return result
    # 如果你某个平台返回的是 dict 或其它类型，这里做一个兜底包一层
    return [result]  # type: ignore[return-value]


def run_crawl_sync(
    platform: str,
    crawler_type: str,
    keywords: Optional[str] = None,
    max_count: Optional[int] = None,
    is_get_comments: Optional[bool] = False,
    is_get_sub_comments: Optional[bool] = False,
    max_comments_count: Optional[int] = None,
    save_data_option: Optional[str] = None,
    login_type: Optional[str] = None,
    cookies: Optional[str] = None,
    nga_search_fid: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    同步封装，给 MCP 的普通函数工具用。
    """
    return asyncio.run(
        run_crawl(
            platform=platform,
            crawler_type=crawler_type,
            keywords=keywords,
            max_count=max_count,
            is_get_comments=is_get_comments,
            is_get_sub_comments=is_get_sub_comments,
            max_comments_count=max_comments_count,
            save_data_option=save_data_option,
            login_type=login_type,
            cookies=cookies,
            nga_search_fid=nga_search_fid,
        )
    )