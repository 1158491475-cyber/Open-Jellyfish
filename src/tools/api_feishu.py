# src/tools/api_feishu.py
import json
import lark_oapi as lark
from lark_oapi.api.im.v1 import *
import config

class FeishuAPI:
    """🌟 顶级通信武器：飞书官方接口直达"""
    
    def __init__(self):
        self.client = lark.Client.builder() \
            .app_id(config.FEISHU_APP_ID) \
            .app_secret(config.FEISHU_APP_SECRET) \
            .log_level(lark.LogLevel.INFO) \
            .build()

    def send_reply(self, message_id, text_content):
        """光速数据直达，无视系统 UI 封锁"""
        try:
            request: ReplyMessageRequest = ReplyMessageRequest.builder() \
                .message_id(message_id) \
                .request_body(ReplyMessageRequestBody.builder()
                    .content(json.dumps({"text": text_content}))
                    .msg_type("text")
                    .build()) \
                .build()
            
            response: ReplyMessageResponse = self.client.im.v1.message.reply(request)
            if not response.success():
                return f"❌ [飞书 API] 击发失败: {response.code}, msg: {response.msg}"
            return f"✅ [飞书 API] 光速传输完毕！已回复消息。"
        except Exception as e:
            return f"❌ [飞书 API] 接口崩溃: {e}"