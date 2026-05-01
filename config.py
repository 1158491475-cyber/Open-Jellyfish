# config.py
import os
ENABLE_BRAIN_VISION = False# 想开启就改成 True
# ==========================================
# ====== 主脑配置 (LLM) ======（必填）
LLM_API_BASE_URL = "https://api.deepseek.com/v1/chat/completions"
LLM_API_KEY = "补充你的sk" 
LLM_MODEL_NAME = "deepseek-chat"
# ====== 副脑视觉配置 (VLM) ======（必填）
VLM_API_URL = "https://ark.cn-beijing.volces.com/api/v3/chat/completions"
VLM_API_KEY = "补充你的sk" 
VLM_MODEL_NAME = "doubao-seed-2-0-pro-260215"
# ==========================================
# 📡 飞书通信中枢配置
# ==========================================
FEISHU_APP_ID = "你的ID"      
FEISHU_APP_SECRET = "你的 SECRET" 

# ==========================================
# ⚙️ 系统运行参数
# ==========================================
EXTRACTOR_MAX_DEPTH = 16 
MOTOR_SEARCH_TIMEOUT = 2

