"""Explicit content types, independent of fishing method/topic tags."""
GUIDE_TAGS = {'技术分享', '装备评测', '钓点攻略', '鱼种知识', '海况解读'}
COMMUNITY_TAGS = {'秀出鱼获', '出钓日记', '求助问答', '约钓交流'}


def resolve_section(section: str | None, tag: str) -> str:
    if tag in GUIDE_TAGS:
        return 'guide'
    if tag in COMMUNITY_TAGS:
        return 'community'
    return section or 'community'
