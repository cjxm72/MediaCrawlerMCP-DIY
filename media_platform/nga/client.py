# -*- coding: utf-8 -*-
import json
import re
from html import unescape
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

import httpx
from tenacity import retry, stop_after_attempt, wait_fixed

import config
from base.base_crawler import AbstractApiClient
from model.m_nga import NgaComment, NgaNote
from proxy.proxy_ip_pool import ProxyIpPool
from tools import utils


class NgaClient(AbstractApiClient):
    """
    NGA bbs.nga.cn HTTP client (read.php / thread.php).
    Based on community-documented web APIs (AgMonk/nga-api-doc, nga-mcp-server).
    """

    _UA = "NGA_WP_JW"
    _HOST = "https://bbs.nga.cn"

    def __init__(
        self,
        timeout: float = 20,
        ip_pool=None,
        default_ip_proxy=None,
        headers: Optional[Dict[str, str]] = None,
        playwright_page=None,
    ):
        self.ip_pool: Optional[ProxyIpPool] = ip_pool
        self.timeout = timeout
        self.default_ip_proxy = default_ip_proxy
        self.headers = headers or {
            "User-Agent": self._UA,
            "Referer": f"{self._HOST}/",
        }
        self.playwright_page = playwright_page

    def _cookie_dict(self) -> Dict[str, str]:
        cookies: Dict[str, str] = {}
        raw = (getattr(config, "COOKIES", None) or "").strip()
        if raw:
            cookies.update(utils.convert_str_cookie_to_dict(raw))
        uid = (getattr(config, "NGA_PASSPORT_UID", None) or "").strip()
        cid = (getattr(config, "NGA_PASSPORT_CID", None) or "").strip()
        if uid:
            cookies["ngaPassportUid"] = uid
        if cid:
            cookies["ngaPassportCid"] = cid
        return cookies

    @staticmethod
    def _strip_bbcode(text: str) -> str:
        if not text:
            return ""
        t = unescape(text)
        t = re.sub(r"\[/?[^\]]+\]", "", t)
        t = re.sub(r"<[^>]+>", "", t)
        return t.strip()

    @staticmethod
    def _parse_nga_json(raw: bytes) -> Dict[str, Any]:
        text = raw.decode("gbk", errors="replace").replace("\t", "")
        return json.loads(text)

    @staticmethod
    def _unwrap_payload(data: Dict[str, Any]) -> Dict[str, Any]:
        inner = data.get("data")
        if isinstance(inner, dict):
            return inner
        return data

    @staticmethod
    def _format_post_time(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, (int, float)):
            from datetime import datetime

            try:
                return datetime.fromtimestamp(int(value)).strftime("%Y-%m-%d %H:%M:%S")
            except (OSError, OverflowError, ValueError):
                return str(value)
        return str(value)

    def _resolve_author(self, post: Dict[str, Any], users: Dict[str, Any]) -> str:
        author = post.get("author", "") or ""
        if author:
            return author
        uid = str(post.get("authorid", "") or "")
        if not uid:
            return ""
        uinfo = users.get(uid)
        if uinfo is None and uid.isdigit():
            uinfo = users.get(int(uid))
        if isinstance(uinfo, dict):
            nick = (uinfo.get("nickname") or "").strip()
            if nick:
                return nick
            uname = (uinfo.get("username") or "").strip()
            if uname and not uname.upper().startswith("UID:"):
                return uname
            return uname or uid
        return uid

    async def _request(self, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self._HOST}/{path}"
        utils.logger.info(f"[NgaClient] GET {url}?{urlencode(params)}")
        async with httpx.AsyncClient(
            timeout=self.timeout,
            proxy=self.default_ip_proxy,
            cookies=self._cookie_dict(),
            headers=self.headers,
            follow_redirects=True,
        ) as client:
            resp = await client.get(url, params=params)
        if resp.status_code != 200:
            try:
                parsed = self._parse_nga_json(resp.content)
                if parsed.get("error"):
                    err = parsed["error"]
                    msg = (
                        " ".join(str(v) for v in err.values())
                        if isinstance(err, dict)
                        else str(err)
                    )
                    raise RuntimeError(f"NGA API error for {path}: {msg}")
            except (json.JSONDecodeError, UnicodeError):
                pass
            raise RuntimeError(f"NGA HTTP {resp.status_code} for {path}")
        parsed = self._parse_nga_json(resp.content)
        if parsed.get("error"):
            err = parsed["error"]
            if isinstance(err, dict):
                msg = " ".join(str(v) for v in err.values())
            else:
                msg = str(err)
            raise RuntimeError(f"NGA API error for {path}: {msg}")
        return parsed

    @retry(stop=stop_after_attempt(3), wait=wait_fixed(1))
    async def get_notes_by_keyword(
        self,
        keyword: str,
        page: int = 1,
        page_size: int = 20,
        fid: Optional[str] = None,
    ) -> List[NgaNote]:
        """Search threads via thread.php?key=&fid= (fid required)."""
        board_fid = (fid or getattr(config, "NGA_SEARCH_FID", "-7") or "-7").strip()
        params = {
            "key": keyword,
            "fid": board_fid,
            "page": str(page),
            "content": getattr(config, "NGA_SEARCH_CONTENT", "0"),
            "__output": "8",
            "__inchst": "UTF8",
        }
        data = await self._request("thread.php", params)
        rows = self._extract_thread_rows(self._unwrap_payload(data))
        notes: List[NgaNote] = []
        for row in rows[:page_size]:
            tid = str(row.get("tid") or "")
            if not tid:
                continue
            notes.append(
                NgaNote(
                    note_id=tid,
                    title=row.get("subject", "") or "",
                    desc="",
                    note_url=f"{self._HOST}/read.php?tid={tid}",
                    publish_time=row.get("post_date", "") or "",
                    user_nickname=row.get("author", "") or "",
                    forum_id=board_fid,
                    forum_name=row.get("forum_name", "") or "",
                    forum_link=f"{self._HOST}/thread.php?fid={board_fid}",
                    total_replay_num=int(row.get("replies", 0) or 0),
                    total_replay_page=0,
                    like_count=0,
                )
            )
        utils.logger.info(f"[NgaClient.get_notes_by_keyword] Got {len(notes)} threads")
        return notes

    def _extract_thread_rows(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Normalize thread.php JSON into {tid, subject, author, ...}."""
        out: List[Dict[str, Any]] = []

        if isinstance(data.get("data"), list):
            for item in data["data"]:
                if isinstance(item, list) and len(item) >= 4:
                    out.append(
                        {
                            "tid": item[0],
                            "fid": item[1] if len(item) > 1 else "",
                            "replies": item[2] if len(item) > 2 else 0,
                            "subject": item[3] if len(item) > 3 else "",
                            "author": item[4] if len(item) > 4 else "",
                        }
                    )
                elif isinstance(item, dict):
                    out.append(item)
            if out:
                return out

        threads = data.get("__T")
        if isinstance(threads, dict):
            # read.php 单帖元数据：顶层含 tid/subject，不是 tid -> 子帖 映射
            tid_one = threads.get("tid")
            if tid_one and isinstance(threads.get("subject"), (str, type(None))):
                if not isinstance(tid_one, (dict, list)):
                    out.append(
                        {
                            "tid": tid_one,
                            "subject": threads.get("subject", "") or "",
                            "author": threads.get("author", "") or "",
                            "replies": threads.get("replies", 0) or 0,
                            "post_date": threads.get("post_date", "")
                            or self._format_post_time(
                                threads.get("postdate")
                                or threads.get("postdatetimestamp")
                            ),
                            "forum_name": threads.get("forum_name", "") or "",
                        }
                    )
                    return out
            for tid, info in threads.items():
                if str(tid).startswith("_"):
                    continue
                if isinstance(info, dict):
                    out.append(
                        {
                            "tid": info.get("tid", tid),
                            "subject": info.get("subject", ""),
                            "author": info.get("author", ""),
                            "replies": info.get("replies", 0),
                            "post_date": info.get("post_date", "")
                            or self._format_post_time(
                                info.get("postdate")
                                or info.get("postdatetimestamp")
                            ),
                            "forum_name": info.get("forum_name", "") or "",
                        }
                    )
        elif isinstance(threads, list):
            for info in threads:
                if isinstance(info, dict):
                    out.append(info)
        return out

    @retry(stop=stop_after_attempt(3), wait=wait_fixed(1))
    async def get_note_by_id(self, note_id: str) -> NgaNote:
        page_data, _ = await self._fetch_read_page(note_id, page=1)
        return self._thread_from_page(note_id, page_data)

    async def _fetch_read_page(
        self, tid: str, page: int = 1
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        params = {
            "tid": str(tid),
            "page": str(page),
            "__output": "8",
            "__inchst": "UTF8",
        }
        data = await self._request("read.php", params)
        payload = self._unwrap_payload(data)
        users = payload.get("__U") or {}
        if not isinstance(users, dict):
            users = {}
        return payload, users

    def _thread_from_page(self, tid: str, data: Dict[str, Any]) -> NgaNote:
        thread = data.get("__T") or {}
        if isinstance(thread, list):
            thread = thread[0] if thread else {}
        if not isinstance(thread, dict):
            thread = {}

        fid = str(thread.get("fid", "") or "")
        title = thread.get("subject", "") or ""
        replies = int(thread.get("replies", 0) or 0)
        total_page = max(1, (replies + 19) // 20)

        users = data.get("__U") or {}
        if not isinstance(users, dict):
            users = {}

        op_content = ""
        replies_map = data.get("__R") or {}
        if isinstance(replies_map, dict):
            for _pid, post in replies_map.items():
                if not isinstance(post, dict):
                    continue
                lou = int(post.get("lou", 0) or 0)
                if lou == 0:
                    op_content = self._strip_bbcode(post.get("content", "") or "")
                    break

        author = thread.get("author", "") or ""
        if not author:
            author = self._resolve_author(thread, users)
        publish_time = self._format_post_time(
            thread.get("postdate") or thread.get("postdatetimestamp")
        )
        return NgaNote(
            note_id=str(tid),
            title=title,
            desc=op_content,
            note_url=f"{self._HOST}/read.php?tid={tid}",
            publish_time=publish_time,
            user_nickname=author,
            forum_id=fid,
            forum_name=thread.get("forum_name", "") or "",
            forum_link=f"{self._HOST}/thread.php?fid={fid}" if fid else "",
            total_replay_num=replies,
            total_replay_page=total_page,
            like_count=int(thread.get("score", 0) or 0),
        )

    async def get_note_all_comments(
        self,
        note_detail: NgaNote,
        crawl_interval: float = 1.0,
        callback=None,
        max_count: int = 10,
        max_sub_comments_count: Optional[int] = None,
    ) -> List[NgaComment]:
        import asyncio

        result: List[NgaComment] = []
        total_pages = note_detail.total_replay_page or 1
        if total_pages == 0 and note_detail.total_replay_num > 0:
            total_pages = (note_detail.total_replay_num + 19) // 20

        for page in range(1, total_pages + 1):
            if len(result) >= max_count:
                break
            data, users = await self._fetch_read_page(note_detail.note_id, page=page)
            batch = self._parse_comments(data, users, note_detail)
            for c in batch:
                if len(result) >= max_count:
                    break
                result.append(c)
            if page < total_pages:
                await asyncio.sleep(crawl_interval)

        utils.logger.info(
            f"[NgaClient.get_note_all_comments] Got {len(result)} replies for tid {note_detail.note_id}"
        )
        return result

    def _parse_comments(
        self,
        data: Dict[str, Any],
        users: Dict[str, Any],
        note_detail: NgaNote,
    ) -> List[NgaComment]:
        replies_map = data.get("__R") or {}
        if not isinstance(replies_map, dict):
            return []

        comments: List[NgaComment] = []
        for pid, post in replies_map.items():
            if not isinstance(post, dict) or str(pid).startswith("_"):
                continue
            lou = int(post.get("lou", 0) or 0)
            if lou == 0:
                continue
            author = self._resolve_author(post, users)

            comments.append(
                NgaComment(
                    comment_id=str(post.get("pid", pid)),
                    parent_comment_id=str(post.get("commented", "") or ""),
                    content=self._strip_bbcode(post.get("content", "") or ""),
                    user_nickname=author,
                    publish_time=self._format_post_time(
                        post.get("postdate") or post.get("postdatetimestamp")
                    ),
                    like_count=int(post.get("score", 0) or 0),
                    note_id=note_detail.note_id,
                    note_url=note_detail.note_url,
                    forum_id=note_detail.forum_id or "",
                    forum_name=note_detail.forum_name or "",
                    forum_link=note_detail.forum_link or "",
                    floor=lou,
                )
            )
        comments.sort(key=lambda c: c.floor)
        return comments

    async def pong(self, browser_context=None) -> bool:
        return True

    async def request(self, method, url, **kwargs):
        async with httpx.AsyncClient(
            timeout=self.timeout,
            proxy=self.default_ip_proxy,
            cookies=self._cookie_dict(),
            headers=self.headers,
        ) as client:
            resp = await client.request(method, url, **kwargs)
        if resp.status_code != 200:
            raise RuntimeError(f"Request failed: {method} {url} -> {resp.status_code}")
        return self._parse_nga_json(resp.content)

    async def update_cookies(self, browser_context=None):
        pass
