# -*- coding: utf-8 -*-
# NGA (bbs.nga.cn) platform configuration

# Detail mode: thread IDs (tid) or full read.php URLs
NGA_SPECIFIED_ID_LIST = []

# Search mode: board fid (required for thread.php?key= search). -7 = 大杂烩; 428 = 手游综合
NGA_SEARCH_FID = "-7"

# Optional passport cookies for login-only boards (or set via COOKIES)
# 搜索 thread.php（尤其 fid=-7 大杂烩）通常需要浏览器 Cookie：把已登录 bbs.nga.cn 后的 Cookie 整串写入环境变量 COOKIES 或 MCP 的 cookies 参数。
NGA_PASSPORT_UID = ""
NGA_PASSPORT_CID = ""

# Search: 0 = title only, 1 = title + OP body
NGA_SEARCH_CONTENT = "0"
