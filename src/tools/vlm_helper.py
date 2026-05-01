# -*- coding: utf-8 -*-
"""
VLM 视觉辅助工具
用于处理 UI 自动化中的复杂视觉任务
"""

import os
import sys
import base64
import json
import time
import traceback
from PIL import Image, ImageDraw, ImageGrab
import requests
import pyautogui

class VLMHelper:
    def __init__(self, api_key=None, base_url=None, model=None):
        # 从 config 读取配置
        import config
        self.api_key = api_key or config.VLM_API_KEY
        self.base_url = base_url or config.VLM_API_URL
        self.model = model or config.VLM_MODEL_NAME
        
        self._last_screenshot = None
        self._last_thumb_size = None
        self._last_screen_size = None
    
    def capture_screen_b64(self, max_size=1536):
        """截图并返回 base64 和尺寸信息"""
        try:
            screenshot = ImageGrab.grab()
            orig_size = screenshot.size
            self._last_screen_size = orig_size
            
            # 压缩
            screenshot.thumbnail((max_size, max_size))
            self._last_thumb_size = screenshot.size
            self._last_screenshot = screenshot
            
            from io import BytesIO
            buffered = BytesIO()
            screenshot.save(buffered, format="JPEG", quality=85)
            img_str = base64.b64encode(buffered.getvalue()).decode('utf-8')
            return img_str, screenshot.size, orig_size, screenshot
        except Exception as e:
            print(f"❌ 截图失败: {e}")
            return None, None, None, None
    
    def find_element(self, target_name, description=None):
        """
        在屏幕上寻找指定的 UI 元素
        返回: (x, y) 物理屏幕坐标
        """
        print(f"🎨 [VLM助手] 寻找目标: '{target_name}'")
        
        b64_image, thumb_size, screen_size, pil_image = self.capture_screen_b64()
        if not b64_image:
            return None
        
        system_prompt = "You are a screen parsing agent. Output bounding boxes in [ymin, xmin, ymax, xmax] format, scaled 0-1000."
        
        if description:
            user_prompt = f"""
            Find the element: "{target_name}" ({description}).
            Return JSON: {{"box_2d": [ymin, xmin, ymax, xmax]}} or {{"box_2d": null}} if not found.
            ONLY JSON.
            """
        else:
            user_prompt = f"""
            Find the icon/button/text "{target_name}" in the screenshot.
            Return JSON: {{"box_2d": [ymin, xmin, ymax, xmax]}} or {{"box_2d": null}}.
            ONLY JSON.
            """
        
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": [
                    {"type": "text", "text": user_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_image}"}}
                ]}
            ],
            "max_tokens": 500,
            "temperature": 0.1
        }
        
        try:
            resp = requests.post(self.base_url, headers=headers, json=payload, timeout=30)
            if resp.status_code != 200:
                print(f"❌ API 错误: {resp.text}")
                return None
            
            result = resp.json()
            content = result["choices"][0]["message"]["content"]
            content = content.replace("```json", "").replace("```", "").strip()
            
            start = content.find("{")
            end = content.rfind("}") + 1
            if start != -1 and end > start:
                content = content[start:end]
            
            data = json.loads(content)
            box = data.get("box_2d")
            
            if box and len(box) == 4:
                ymin, xmin, ymax, xmax = box
                norm_center_x = (xmin + xmax) / 2
                norm_center_y = (ymin + ymax) / 2
                screen_w, screen_h = screen_size
                final_x = int((norm_center_x / 1000) * screen_w)
                final_y = int((norm_center_y / 1000) * screen_h)
                print(f"  ✅ 找到 '{target_name}' 在 ({final_x}, {final_y})")
                return final_x, final_y
            else:
                print(f"  ❌ 未找到 '{target_name}'")
                return None
        except Exception as e:
            print(f"❌ VLM 调用失败: {e}")
            return None
    
    def describe_screen(self, question):
        """描述当前屏幕（用于复杂情况）"""
        b64_image, _, screen_size, _ = self.capture_screen_b64()
        if not b64_image:
            return None
        
        prompt = f"请观察截图并回答：{question} 只输出描述文字，不要返回 JSON。"
        
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": self.model,
            "messages": [
                {"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_image}"}}
                ]}
            ],
            "max_tokens": 500,
            "temperature": 0.1
        }
        
        try:
            resp = requests.post(self.base_url, headers=headers, json=payload, timeout=30)
            if resp.status_code == 200:
                return resp.json()["choices"][0]["message"]["content"]
        except:
            pass
        return None
    
    def solve_captcha(self):
        """识别验证码（后续扩展）"""
        # 预留接口
        pass

# 单例
_vlm_helper = None

def get_vlm_helper():
    global _vlm_helper
    if _vlm_helper is None:
        _vlm_helper = VLMHelper()
    return _vlm_helper