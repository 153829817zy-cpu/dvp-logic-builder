import os
from datetime import datetime

from mongoengine import Document, EmbeddedDocument, EmbeddedDocumentField, fields

from models.agent_config_store import (
    FileAgentConfig,
    get_file_agent_config,
    _mask_key,
)


class ChatMessageEmbedded(EmbeddedDocument):
    role = fields.StringField(required=True)
    content = fields.StringField(required=True)
    created_at = fields.DateTimeField(default=datetime.utcnow)


class AgentConfig(Document):
    cursor_api_key = fields.StringField(default='')
    default_model = fields.StringField(default='composer-2.5')
    enabled_models = fields.ListField(fields.StringField(), default=['composer-2.5'])
    classification_prompt = fields.StringField()
    chat_system_prompt = fields.StringField()
    workspace_cwd = fields.StringField(default='')
    updated_at = fields.DateTimeField(default=datetime.utcnow)

    meta = {'collection': 'agent_config'}

    @classmethod
    def get_singleton(cls):
        from models.agent_config_store import get_file_agent_config, mirror_agent_config_to_file, resolve_cursor_api_key

        file_cfg = get_file_agent_config()
        try:
            cfg = cls.objects.first()
            if not cfg:
                cfg = cls(workspace_cwd=os.getcwd())
                file_key = resolve_cursor_api_key(file_cfg)
                if file_key:
                    cfg.cursor_api_key = file_key
                cfg.save()
                mirror_agent_config_to_file(cfg)
                return cfg
            if not resolve_cursor_api_key(cfg):
                file_key = resolve_cursor_api_key(file_cfg)
                if file_key:
                    cfg.cursor_api_key = file_key
                    cfg.save()
            elif resolve_cursor_api_key(cfg):
                mirror_agent_config_to_file(cfg)
            return cfg
        except Exception:
            return file_cfg

    def to_safe_dict(self):
        from models.agent_config_store import get_system_rules
        return {
            'id': str(self.id) if getattr(self, 'id', None) else 'file',
            'has_api_key': bool(self.cursor_api_key),
            'api_key_masked': _mask_key(self.cursor_api_key),
            'default_model': self.default_model,
            'enabled_models': self.enabled_models or [],
            'system_rules': get_system_rules(),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class TokenUsageLog(Document):
    operation = fields.StringField(required=True)
    model = fields.StringField(default='')
    prompt_chars = fields.IntField(default=0)
    response_chars = fields.IntField(default=0)
    estimated_tokens = fields.IntField(default=0)
    run_id = fields.StringField()
    agent_id = fields.StringField()
    status = fields.StringField(default='success')
    error_message = fields.StringField()
    created_at = fields.DateTimeField(default=datetime.utcnow)

    meta = {'collection': 'token_usage_logs', 'ordering': ['-created_at']}


class ChatSession(Document):
    agent_id = fields.StringField(required=True)
    title = fields.StringField(default='测试对话')
    messages = fields.ListField(EmbeddedDocumentField(ChatMessageEmbedded), default=list)
    model = fields.StringField(default='')
    created_at = fields.DateTimeField(default=datetime.utcnow)
    updated_at = fields.DateTimeField(default=datetime.utcnow)

    meta = {'collection': 'chat_sessions', 'ordering': ['-updated_at']}
