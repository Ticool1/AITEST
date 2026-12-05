"""DRF 渲染器扩展。"""
from rest_framework.renderers import BaseRenderer


class ServerSentEventsRenderer(BaseRenderer):
    """允许客户端 Accept: text/event-stream，避免内容协商返回 406。"""

    media_type = 'text/event-stream'
    format = 'event-stream'
    charset = 'utf-8'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data
