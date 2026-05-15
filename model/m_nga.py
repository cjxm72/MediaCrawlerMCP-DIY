# -*- coding: utf-8 -*-
from typing import List, Optional

from pydantic import BaseModel, Field


class NgaNote(BaseModel):
    """NGA forum thread (主题帖)"""

    note_id: str = Field(..., description="Thread ID (tid)")
    title: str = Field(default="", description="Thread title")
    desc: str = Field(default="", description="First floor / OP content")
    note_url: str = Field(..., description="Thread URL")
    publish_time: str = Field(default="", description="Publish time")
    user_link: str = Field(default="", description="Author profile link")
    user_nickname: str = Field(default="", description="Author nickname")
    user_avatar: str = Field(default="", description="Author avatar URL")
    forum_name: str = Field(default="", description="Board name")
    forum_id: str = Field(default="", description="Board fid")
    forum_link: str = Field(default="", description="Board URL")
    total_replay_num: int = Field(default=0, description="Reply count")
    total_replay_page: int = Field(default=0, description="Total reply pages")
    like_count: int = Field(default=0, description="Score / likes on OP")
    ip_location: Optional[str] = Field(default="", description="IP location")
    source_keyword: str = Field(default="", description="Source keyword")


class NgaComment(BaseModel):
    """NGA reply (楼层)"""

    comment_id: str = Field(..., description="Post ID (pid)")
    parent_comment_id: str = Field(default="", description="Parent pid if sub-reply")
    content: str = Field(default="", description="Reply content")
    user_link: str = Field(default="", description="Author profile link")
    user_nickname: str = Field(default="", description="Author nickname")
    user_avatar: str = Field(default="", description="Author avatar")
    publish_time: str = Field(default="", description="Post time")
    ip_location: Optional[str] = Field(default="", description="IP location")
    sub_comment_count: int = Field(default=0, description="Sub-reply count")
    sub_comment_list: List["NgaComment"] = Field(default_factory=list)
    like_count: int = Field(default=0, description="Score")
    note_id: str = Field(..., description="Thread tid")
    note_url: str = Field(default="", description="Thread URL")
    forum_id: str = Field(default="", description="Board fid (denormalized for DB)")
    forum_name: str = Field(default="", description="Board name")
    forum_link: str = Field(default="", description="Board URL")
    floor: int = Field(default=0, description="Floor number (lou)")
