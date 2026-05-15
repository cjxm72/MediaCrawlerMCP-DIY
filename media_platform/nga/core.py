# -*- coding: utf-8 -*-
import asyncio
import re
from typing import List, Optional

import config
from base.base_crawler import AbstractCrawler
from model.m_nga import NgaNote
from tools import utils
from var import crawler_type_var, source_keyword_var

from .client import NgaClient


class NgaCrawler(AbstractCrawler):
    nga_client: NgaClient

    def __init__(self) -> None:
        self.user_agent = "NGA_WP_JW"
        self.results = {"notes": [], "comments": {}}

    @staticmethod
    def _normalize_tid(raw: str) -> str:
        s = (raw or "").strip()
        if not s:
            return s
        m = re.search(r"[?&]tid=(\d+)", s, re.I)
        if m:
            return m.group(1)
        if s.isdigit():
            return s
        return s

    async def start(self) -> list[dict]:
        httpx_proxy = None
        ip_proxy_pool = None
        if config.ENABLE_IP_PROXY:
            from proxy.proxy_ip_pool import IpInfoModel, create_ip_pool
            from tools import utils as u

            ip_proxy_pool = await create_ip_pool(
                config.IP_PROXY_POOL_COUNT, enable_validate_ip=True
            )
            ip_proxy_info: IpInfoModel = await ip_proxy_pool.get_proxy()
            _, httpx_proxy = u.format_proxy_info(ip_proxy_info)

        self.nga_client = NgaClient(
            timeout=20,
            ip_pool=ip_proxy_pool,
            default_ip_proxy=httpx_proxy,
            headers={"User-Agent": self.user_agent},
        )

        crawler_type_var.set(config.CRAWLER_TYPE)

        if config.CRAWLER_TYPE == "search":
            await self.search()
        elif config.CRAWLER_TYPE == "detail":
            await self.get_specified_notes()
        elif config.CRAWLER_TYPE == "creator":
            raise NotImplementedError("NGA creator mode is not supported yet.")
        else:
            pass

        utils.logger.info("[NgaCrawler.start] NGA crawler finished")

        for note in self.results["notes"]:
            note_id = note.get("note_id")
            note["comments"] = self.results["comments"].get(note_id, [])
        return self.results["notes"]

    async def search(self) -> None:
        utils.logger.info("[NgaCrawler.search] Begin search NGA keywords")
        start_page = config.START_PAGE

        for keyword in config.KEYWORDS.split(","):
            keyword = keyword.strip()
            if not keyword:
                continue
            source_keyword_var.set(keyword)
            page = 1
            while (page - start_page) * 20 < config.CRAWLER_MAX_NOTES_COUNT:
                if page < start_page:
                    page += 1
                    continue
                try:
                    notes_list: List[NgaNote] = await self.nga_client.get_notes_by_keyword(
                        keyword=keyword,
                        page=page,
                        page_size=20,
                    )
                    if not notes_list:
                        break
                    await self.get_specified_notes(
                        note_id_list=[n.note_id for n in notes_list]
                    )
                    if len(self.results["notes"]) >= config.CRAWLER_MAX_NOTES_COUNT:
                        break
                    page += 1
                    await asyncio.sleep(config.CRAWLER_MAX_SLEEP_SEC)
                except Exception as ex:
                    utils.logger.error(
                        f"[NgaCrawler.search] Error page={page} keyword={keyword}: {ex}"
                    )
                    break

    async def launch_browser(self, chromium=None, playwright_proxy=None, user_agent=None, headless=True):
        raise NotImplementedError("NGA HTTP mode does not use a browser")

    async def get_specified_notes(self, note_id_list: Optional[List[str]] = None):
        if note_id_list is None:
            note_id_list = list(config.NGA_SPECIFIED_ID_LIST)
        note_id_list = [
            self._normalize_tid(nid) for nid in note_id_list if (nid or "").strip()
        ]
        semaphore = asyncio.Semaphore(config.MAX_CONCURRENCY_NUM)
        task_list = [
            self._get_note_detail_task(note_id=nid, semaphore=semaphore)
            for nid in note_id_list
        ]
        note_details = await asyncio.gather(*task_list)
        note_details_valid: List[NgaNote] = []

        for note_detail in note_details:
            if note_detail is None:
                continue
            if len(self.results["notes"]) >= config.CRAWLER_MAX_NOTES_COUNT:
                break
            note_details_valid.append(note_detail)
            self.results["notes"].append(
                note_detail.model_dump()
                if hasattr(note_detail, "model_dump")
                else note_detail.dict()
            )
            try:
                from store import nga as nga_store

                await nga_store.update_nga_note(note_detail)
            except Exception as db_err:
                utils.logger.warning(f"[NgaCrawler] store note failed: {db_err}")

        await self._batch_get_note_comments(note_details_valid)

    async def _get_note_detail_task(
        self, note_id: str, semaphore: asyncio.Semaphore
    ) -> Optional[NgaNote]:
        async with semaphore:
            try:
                utils.logger.info(f"[NgaCrawler] Fetching tid={note_id}")
                return await self.nga_client.get_note_by_id(note_id)
            except Exception as ex:
                utils.logger.error(f"[NgaCrawler] Detail error tid={note_id}: {ex}")
                return None

    async def _batch_get_note_comments(self, note_detail_list: List[NgaNote]):
        if not config.ENABLE_GET_COMMENTS:
            return
        semaphore = asyncio.Semaphore(config.MAX_CONCURRENCY_NUM)
        await asyncio.gather(
            *[
                self._get_comments_task(note_detail, semaphore)
                for note_detail in note_detail_list
            ]
        )

    async def _get_comments_task(
        self, note_detail: NgaNote, semaphore: asyncio.Semaphore
    ):
        async with semaphore:
            try:
                comments = await self.nga_client.get_note_all_comments(
                    note_detail=note_detail,
                    crawl_interval=config.CRAWLER_MAX_SLEEP_SEC,
                    max_count=config.CRAWLER_MAX_COMMENTS_COUNT_SINGLENOTES,
                )
                self.results["comments"][note_detail.note_id] = [
                    c.model_dump() if hasattr(c, "model_dump") else c.dict()
                    for c in comments
                ] if comments else []
                if comments:
                    try:
                        from store import nga as nga_store

                        await nga_store.batch_update_nga_note_comments(
                            note_detail.note_id, comments
                        )
                    except Exception as db_err:
                        utils.logger.warning(
                            f"[NgaCrawler] store comments failed: {db_err}"
                        )
            except Exception as ex:
                utils.logger.error(
                    f"[NgaCrawler] Comments error tid={note_detail.note_id}: {ex}"
                )
