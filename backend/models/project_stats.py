from datetime import datetime

from mongoengine import Document, fields


class ProjectStatsSnapshot(Document):
    """RDMP 项目概览最近一次完整拉取结果。"""

    snapshot_key = fields.StringField(required=True, unique=True, default='latest')
    stats_list = fields.ListField(fields.DictField(), default=list)
    project_total = fields.IntField(default=0)
    refreshed_at = fields.DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'rdmp_project_stats_snapshots',
        'indexes': ['-refreshed_at'],
    }
