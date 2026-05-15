# -*- coding: utf-8 -*-
from typing import List

import config
from model.m_nga import NgaComment, NgaNote
from tools import utils
from var import source_keyword_var

from ._store_impl import *


class NgaStoreFactory:
    STORES = {
        "csv": NgaCsvStoreImplement,
        "db": NgaDbStoreImplement,
        "postgres": NgaDbStoreImplement,
        "json": NgaJsonStoreImplement,
        "jsonl": NgaJsonlStoreImplement,
        "sqlite": NgaSqliteStoreImplement,
        "mongodb": NgaMongoStoreImplement,
        "excel": NgaExcelStoreImplement,
    }

    @staticmethod
    def create_store() -> AbstractStore:
        store_class = NgaStoreFactory.STORES.get(config.SAVE_DATA_OPTION)
        if not store_class:
            raise ValueError(
                "[NgaStoreFactory.create_store] Invalid save option for NGA store"
            )
        return store_class()


async def batch_update_nga_notes(note_list: List[NgaNote]):
    if not note_list:
        return
    for note_item in note_list:
        await update_nga_note(note_item)


async def update_nga_note(note_item: NgaNote):
    note_item.source_keyword = source_keyword_var.get()
    save_note_item = note_item.model_dump()
    save_note_item.update({"last_modify_ts": utils.get_current_timestamp()})
    utils.logger.info(f"[store.nga.update_nga_note] nga note: {save_note_item.get('note_id')}")
    await NgaStoreFactory.create_store().store_content(save_note_item)


async def batch_update_nga_note_comments(note_id: str, comments: List[NgaComment]):
    if not comments:
        return
    for comment_item in comments:
        await update_nga_note_comment(note_id, comment_item)


async def update_nga_note_comment(note_id: str, comment_item: NgaComment):
    save_comment_item = comment_item.model_dump(exclude={"sub_comment_list"})
    save_comment_item.update({"last_modify_ts": utils.get_current_timestamp()})
    utils.logger.info(
        f"[store.nga.update_nga_note_comment] nga tid={note_id} pid={save_comment_item.get('comment_id')}"
    )
    await NgaStoreFactory.create_store().store_comment(save_comment_item)
