from datetime import datetime

from mongoengine import Document, EmbeddedDocument, EmbeddedDocumentField, fields


class DvpRowEmbedded(EmbeddedDocument):
    seq = fields.StringField()
    check_id = fields.StringField()
    visit = fields.StringField()
    form_name = fields.StringField()
    field_label = fields.StringField()
    check_content = fields.StringField()
    query_desc = fields.StringField()
    check_method = fields.StringField()
    row_index = fields.IntField()


class GeneratedRuleEmbedded(EmbeddedDocument):
    rule_oid = fields.StringField()
    rule_name = fields.StringField()
    rule_desc = fields.StringField()
    scene = fields.StringField()
    check_type = fields.StringField()
    check_type_label = fields.StringField()
    readable_rule = fields.StringField()
    logic_expression = fields.StringField()
    query_desc = fields.StringField()
    needs_manual = fields.BooleanField(default=False)
    manual_reason = fields.StringField()
    detail = fields.DictField()


class BuildRecord(Document):
    project_id = fields.StringField(default='')
    filename = fields.StringField(required=True)
    total_rows = fields.IntField(default=0)
    type_stats = fields.DictField()
    required_metrics = fields.DictField()
    rules = fields.ListField(EmbeddedDocumentField(GeneratedRuleEmbedded))
    created_at = fields.DateTimeField(default=datetime.utcnow)

    meta = {'collection': 'dvp_build_records', 'ordering': ['-created_at']}
