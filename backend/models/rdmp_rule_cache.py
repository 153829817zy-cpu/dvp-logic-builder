from datetime import datetime

from mongoengine import Document, fields


class RdmpRuleCacheState(Document):
    """某个本地项目当前 RDMP 规则快照的刷新状态。"""

    local_project_id = fields.StringField(required=True, unique=True)
    rdmp_project_id = fields.StringField(required=True)
    project_name = fields.StringField()
    project_code = fields.StringField()
    version_id = fields.StringField()
    snapshot_id = fields.StringField()
    active_batch_id = fields.StringField()
    rule_count = fields.IntField(default=0)
    detail_count = fields.IntField(default=0)
    failed_count = fields.IntField(default=0)
    refreshed_at = fields.DateTimeField(default=datetime.utcnow)
    last_error = fields.StringField()

    meta = {'collection': 'rdmp_rule_cache_states', 'indexes': ['-refreshed_at']}


class RdmpRuleProfileSyncState(Document):
    """当前 RDMP 账号全量规则画像同步的可恢复进度。"""

    scope = fields.StringField(required=True, unique=True, default='current_account')
    status = fields.StringField(default='idle')
    total_projects = fields.IntField(default=0)
    completed_projects = fields.IntField(default=0)
    synced_projects = fields.IntField(default=0)
    failed_projects = fields.IntField(default=0)
    synced_rules = fields.IntField(default=0)
    current_project_id = fields.StringField()
    current_project_name = fields.StringField()
    started_at = fields.DateTimeField()
    finished_at = fields.DateTimeField()
    last_error = fields.StringField()
    updated_at = fields.DateTimeField(default=datetime.utcnow)

    meta = {'collection': 'rdmp_rule_profile_sync_states'}


class RdmpRuleCache(Document):
    """单条 RDMP 规则的列表行与完整详情，避免项目级大文档超过 MongoDB 限制。"""

    local_project_id = fields.StringField(required=True)
    rdmp_project_id = fields.StringField(required=True)
    snapshot_id = fields.StringField()
    rule_id = fields.StringField(required=True)
    rule_oid = fields.StringField()
    rule_name = fields.StringField()
    query_description = fields.StringField()
    target_path = fields.StringField()
    target_field_name = fields.StringField()
    target_field_oid = fields.StringField()
    target_field_uid = fields.StringField()
    target_form_name = fields.StringField()
    target_visit_name = fields.StringField()
    condition_expression = fields.StringField()
    result_expression = fields.StringField()
    writing_pattern = fields.StringField()
    sync_batch_id = fields.StringField(required=True)
    list_data = fields.DictField(default=dict)
    detail_data = fields.DictField(default=dict)
    parsed_content = fields.DictField(default=dict)
    refreshed_at = fields.DateTimeField(default=datetime.utcnow)

    meta = {
        'collection': 'rdmp_rule_cache',
        'indexes': [
            {'fields': ['local_project_id', 'sync_batch_id', 'rule_id'], 'unique': True},
            'local_project_id',
            'rule_oid',
            'rule_name',
            'target_path',
            'target_field_oid',
        ],
    }
