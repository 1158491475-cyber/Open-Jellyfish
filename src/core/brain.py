# -*- coding: utf-8 -*-
import time, json, requests, re, sys, os, base64
import cv2
import numpy as np 
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))
import config
import uiautomation as auto
from src.core.vision_engine import VisionEngine
from src.core.sentinel import SentinelRadar
from src.core.motor import Motor
from src.core.vlm_sub_brain import VLMSubBrain
from src.tools.api_feishu import FeishuAPI
from src.tools.sys_interpreter import CodeInterpreter
from src.tools.app_launcher import get_all_shortcuts, launch_app
from src.tools.vlm_helper import get_vlm_helper

class OmniBrain:
    def __init__(self, use_vlm=None):
        # --------------------------------------------------
        # 感知开关核心逻辑
        # --------------------------------------------------
        if use_vlm is not None:
            self.image_perception_enabled = use_vlm
        else:
            self.image_perception_enabled = getattr(config, "ENABLE_BRAIN_VISION", True)



        from src.core.perception import SpatialPerceptionHub
        self.eyes = VisionEngine()

        # 🆕 OCR 引擎预热（提前加载模型，避免首次调用时等待）
        print(f"  🔥 [系统预热] 正在加载识别模型...")
        try:
            # 创建一个虚拟的空白图片进行预热
            dummy_img = np.zeros((100, 100, 3), dtype=np.uint8)
            if not hasattr(self.eyes, 'ocr_reader'):
                from paddleocr import PaddleOCR
                import logging
                logging.getLogger("ppocr").setLevel(logging.ERROR)
                self.eyes.ocr_reader = PaddleOCR(use_angle_cls=False, lang="ch", show_log=False)
            # 执行一次空识别来触发模型加载
            _ = self.eyes.ocr_reader.ocr(dummy_img, det=False, cls=False)
            print(f"  ✅ [系统预热] 模型加载完成")
        except Exception as e:
            print(f"  ⚠️ [系统预热] 失败: {e}")


        self.perception_hub = SpatialPerceptionHub()
        self.radar = SentinelRadar(check_interval=1.0, diff_threshold=0.035)
        self.muscle = Motor()
        self.sub_brain = VLMSubBrain()
        self.last_sub_brain_scan_time = 0
        self.sub_brain_cooldown = 3600
        self.last_captured_msg = None
        self._last_flat_nodes = []
        self._current_wait_zone = None
        self._last_replied_image_y = 0
        self.current_app_skill = None



        try:
            from src.core.skill_manager import SkillManager
            self.sm = SkillManager()
        except ImportError:
            self.sm = None

        self.tool_feishu = FeishuAPI()
        self.tool_code = CodeInterpreter()
        self.target_window = None
        self.target_pid = None
        self._last_win_pos = (0, 0)
        self._current_raw_img = None
        self.current_app_name = "桌面"  # 当前应用名称（类变量，持久化）

        # ==========================================================
        # 🆕 VLM 视觉辅助模式（兜底机制）
        # ==========================================================
        self.vlm_helper = get_vlm_helper()
        self.vlm_mode = False          # 是否处于 VLM 模式
        self.vlm_rounds = 0            # VLM 已执行回合数
        self.max_vlm_rounds = 2        # 最多连续 VLM 回合数



        # 进度记录变量
        self.current_macro_plan = []      # 当前全局计划
        self.current_step_index = 0       # 当前执行到第几步
        self.is_first_round = True        # 是否首次执行
        self.skill_builder = None   # 技能构建器实例





        # 文档阅读区检测
        self.docs_folder = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), '文档阅读区')
        self._check_docs_folder()

    def _check_docs_folder(self):
        """检查文档阅读区是否有文档"""
        if not os.path.exists(self.docs_folder):
            os.makedirs(self.docs_folder, exist_ok=True)
            print(f"\n📁 [文档阅读区] 文件夹已创建：{self.docs_folder}")
            print(f"💡 提示：你可以在此放置文档（.txt/.doc/.docx/.md/.pdf），然后说“阅读文档”让系统学习，生成针对某个应用的专属 skills。")
            return
        
        docs = [f for f in os.listdir(self.docs_folder) 
                if f.endswith(('.txt', '.doc', '.docx', '.md', '.pdf'))]
        
        if docs:
            doc_list = "\n".join([f"  - {d}" for d in docs])
            print(f"\n📁 [文档阅读区] 发现 {len(docs)} 个文档：\n{doc_list}")
            print(f"💡 提示：你可以说“阅读文档”来让系统学习这些文档内容，生成针对某个应用的专属 skills。")
        else:
            print(f"\n📁 [文档阅读区] 文件夹存在但暂无文档：{self.docs_folder}")
            print(f"💡 提示：你可以在此放置文档（.txt/.doc/.docx/.md/.pdf），然后说“阅读文档”让系统学习，生成针对某个应用的专属 skills。")


    def _call_llm_simple(self, prompt: str) -> str:
        """简单 LLM 调用"""
        import requests
        headers = {"Authorization": f"Bearer {config.LLM_API_KEY}", "Content-Type": "application/json"}
        payload = {"model": config.LLM_MODEL_NAME, "messages": [{"role": "user", "content": prompt}], "temperature": 0.3}
        try:
            response = requests.post(config.LLM_API_BASE_URL, headers=headers, json=payload, timeout=60)
            return response.json()['choices'][0]['message']['content'].strip()
        except Exception as e:
            return f"调用LLM失败：{e}"






    def _is_windows_system_window(self, window):
        """判断当前窗口是否为Windows系统窗口"""
        try:
            import psutil
            process_id = window.GetProcessId()
            process = psutil.Process(process_id)
            process_name = process.name().lower()
            class_name = window.ClassName
            
            # 条件1：进程名是 explorer.exe 且类名匹配系统窗口
            if process_name == "explorer.exe":
                system_classes = [
                    "Progman", "WorkerW", "CabinetWClass", "Shell_TrayWnd",
                    "Shell_SecondaryTrayWnd", "SysListView32", "DirectUIHWND"
                ]
                if class_name in system_classes:
                    return True
            
            # 条件2：进程名是系统设置相关
            system_processes = [
                "systemsettings.exe", "startmenuexperiencehost.exe",
                "searchhost.exe", "actioncenter.exe"
            ]
            if process_name in system_processes:
                return True
            
            # 条件3：窗口类名是系统独有
            system_only_classes = [
                "Windows.UI.Core.CoreWindow", "ApplicationFrameWindow"
            ]
            if class_name in system_only_classes:
                return True
            
            return False
        except Exception as e:
            return False

    def _get_foreground_window(self):
        """直接获取当前前台窗口（用户正在操作的窗口）"""
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return "Unknown", 0, 0
            
            length = user32.GetWindowTextLengthW(hwnd) + 1
            buffer = ctypes.create_unicode_buffer(length)
            user32.GetWindowTextW(hwnd, buffer, length)
            title = buffer.value
            
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            
            return title, pid.value, hwnd
        except Exception as e:
            print(f"  ⚠️ [获取前台窗口失败] {e}")
            return "Unknown", 0, 0




    def _get_window_rect(self, hwnd):
        """获取窗口的屏幕坐标"""
        try:
            import ctypes
            from ctypes import wintypes
            rect = wintypes.RECT()
            ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
            return rect.left, rect.top, rect.right, rect.bottom
        except:
            return 0, 0, 0, 0




    def _extract_app_name_from_goal(self, goal):
        """从用户指令中提取真正的应用名称（交给 LLM 判断）"""
        # 直接返回 None，让 LLM 在快捷方式选择时决定
        # 这个函数现在只用于显示日志，不影响实际启动
        return "未知"

        patterns = [
            r'(?:打开|启动|进入|切换到|下载|安装)\s*([a-zA-Z0-9\u4e00-\u9fa5]{2,})',
            r'播放\s*([a-zA-Z0-9\u4e00-\u9fa5]+)\s*的',
        ]
        for pattern in patterns:
            match = re.search(pattern, goal)
            if match:
                return match.group(1).strip()
        return goal.split()[0] if goal.strip() else "未知"




    def _activate_by_process_name(self, app_name):
        """根据应用名激活已有窗口"""
        try:
            import psutil
            import ctypes
            user32 = ctypes.windll.user32
            
            # 常见应用名到进程名的映射
            process_map = {
                "网易云音乐": "cloudmusic.exe",
                "QQ音乐": "QQMusic.exe",
                "qq音乐": "QQMusic.exe",
                "微信": "WeChat.exe",
                "钉钉": "DingTalk.exe",
                "飞书": "Feishu.exe",
                "记事本": "notepad.exe",
                "Edge": "msedge.exe",
                "Chrome": "chrome.exe",
                "百度网盘": "BaiduNetdisk.exe",
                "WPS": "wps.exe",
                "QQ": "QQ.exe"
            }
            
            process_name = process_map.get(app_name, f"{app_name}.exe")
            
            for proc in psutil.process_iter(['pid', 'name']):
                if proc.info['name'].lower() == process_name.lower():
                    pid = proc.info['pid']
                    hwnd = self._get_hwnd_by_pid(pid)
                    if hwnd:
                        user32.ShowWindow(hwnd, 5)
                        user32.SetForegroundWindow(hwnd)
                        return True
            return False
        except Exception as e:
            print(f"  ⚠️ [进程激活失败] {e}")
            return False
    
    def _get_hwnd_by_pid(self, pid):
        """根据 PID 获取窗口句柄"""
        try:
            import win32gui
            def enum_callback(hwnd, hwnds):
                if win32gui.IsWindowVisible(hwnd):
                    if win32gui.GetWindowThreadProcessId(hwnd)[1] == pid:
                        hwnds.append(hwnd)
            hwnds = []
            win32gui.EnumWindows(enum_callback, hwnds)
            return hwnds[0] if hwnds else None
        except:
            return None





    def _get_app_name_from_process(self, pid):
        """根据 PID 获取应用的真实名称"""
        try:
            import psutil
            proc = psutil.Process(pid)
            proc_name = proc.name().lower()
            
            # 反向映射：进程名 -> 应用名（支持多种变体）
            reverse_map = {
                "wechat.exe": "微信",
                "weixin.exe": "微信",  # 添加这行
                "qq.exe": "QQ",
                "dingtalk.exe": "钉钉",
                "feishu.exe": "飞书",
                "cloudmusic.exe": "网易云音乐",
                "qqmusic.exe": "QQ音乐",
                "notepad.exe": "记事本",
                "msedge.exe": "Edge",
                "chrome.exe": "Chrome",
                "baidunetdisk.exe": "百度网盘",
                "wps.exe": "WPS",
            }
            
            for key, value in reverse_map.items():
                if key == proc_name:
                    return value
            
            # 如果不在映射表中，返回进程名（去掉.exe）
            return proc_name.replace(".exe", "").capitalize()
        except Exception as e:
            print(f"  ⚠️ [获取应用名失败] {e}")
            return "未知应用"






    def _ask_llm_to_choose_app(self, goal, shortcuts, current_window_title=None):
        """让LLM分析任务，自主决策需要启动哪个应用"""
        if not shortcuts:
            return None, False
        
        shortcuts_str = "\n".join([f"- {s}" for s in shortcuts[:50]])
        
        # 构建当前状态描述
        current_state = ""
        if current_window_title and current_window_title != "Unknown":
            current_state = f"\n【当前已打开的窗口】: {current_window_title}"
        
        prompt = f"""请分析用户的任务，判断是否需要启动新应用，或者使用当前已打开的窗口。

【用户任务】：
{goal}
{current_state}

【系统中可用的应用快捷方式】：
{shortcuts_str}

【分析规则】：
1. 如果用户明确说"已经打开了XX"或任务描述中暗示某个应用已在运行，优先使用当前窗口
2. 如果用户要求打开、启动某个应用，在快捷方式中寻找最匹配的
3. 如果是聊天、发送消息等任务，判断目标应用是否为聊天软件
4. 如果当前窗口已经满足任务需求，app_name 返回当前窗口名称
5. 如果不需要启动任何应用（如纯对话、查询信息），app_name 返回 null

返回JSON格式：
{{"app_name": "应用名称或null", "is_chat": true/false, "reason": "决策理由"}}

只输出JSON，不要输出其他内容。
"""
        try:
            headers = {"Authorization": f"Bearer {config.LLM_API_KEY}", "Content-Type": "application/json"}
            payload = {
                "model": config.LLM_MODEL_NAME,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1,
                "max_tokens": 150
            }
            response = requests.post(config.LLM_API_BASE_URL, headers=headers, json=payload, timeout=30)
            result = response.json()['choices'][0]['message']['content'].strip()
            print(f"  📝 [LLM决策] {result}")
            
            import json as json_lib
            start = result.find('{')
            end = result.rfind('}') + 1
            if start != -1 and end != 0:
                json_str = result[start:end]
                data = json_lib.loads(json_str)
            else:
                data = json_lib.loads(result)
            
            app_name = data.get("app_name")
            is_chat = data.get("is_chat", False)
            reason = data.get("reason", "")
            
            print(f"  🎯 [决策理由] {reason}")
            
            if not app_name or app_name == "null":
                return None, False
            return app_name, is_chat
        except Exception as e:
            print(f"  ⚠️ [LLM决策失败] {e}")
            return None, False






    def _ask_llm(self, goal, ui_summary, history_list, app_name="未知应用"):
        recent_history = history_list[-30:] if history_list else []
        memory_text = "请自主探索。"  


        # 收集技能列表（去重）
        all_skills = []
        
        # 1. 应用绑定的技能（全部添加）
        if hasattr(self, 'current_app_skill') and self.current_app_skill:
            all_skills.extend(self.current_app_skill)
        
        # 2. 关键词触发的技能（去重添加）
        if self.sm:
            for skill in self.sm.retrieve_skills(goal):
                if skill not in all_skills:
                    all_skills.append(skill)
        
        # 统一格式化输出
        all_skills_text = ""
        self._skill_chat_mode = False
        for skill in all_skills:
            skill_name = skill.get("skill_name", "未知技能")
            tactics_list = skill.get("tactics", [])
            knowledge_data = skill.get("knowledge_data", {})

            # 🔍 调试：打印每个技能的 chat_mode
            print(f"  🔍 [技能检查] {skill_name}: chat_mode={skill.get('chat_mode')}")

            # 🆕 检查技能是否要求聊天模式
            if skill.get("chat_mode"):
                self._skill_chat_mode = True
                print(f"  ✅ [技能挂载] {skill_name} 已开启聊天模式")
            
            all_skills_text += f"\n【{skill_name}】\n"
            
            if knowledge_data:
                all_skills_text += "\n📊 **知识数据**：\n"
                all_skills_text += json.dumps(knowledge_data, ensure_ascii=False, indent=2)
                all_skills_text += "\n"
            
            if tactics_list:
                all_skills_text += "\n📋 **行为准则**：\n"
                for tactic in tactics_list:
                    all_skills_text += f"- {tactic}\n"
            all_skills_text += "\n"
        
        dynamic_tactics = all_skills_text
        
        system_prompt = f"""# Role: Open Jellyfish 全地形特工
你是一个具备顶级空间感知与多步前瞻规划能力的UI自动化大脑。当前屏幕已被混合感知引擎（UIA + CV+OCR）转化为高度结构化的空间情报。


# 【当前应用】
{app_name}
{dynamic_tactics}

# 【空间认知】
- **Zone（大区）**：屏幕被物理切割为多个矩形区块，每个Zone你都应该判断他的区域功能作用。
- **节点**：A系列代表文字/带文字的节点，B系列代表UI图标,C系列代表UIA扫描的按键节点或文字。


# 【底层铁律】
1. 封杀幻觉：操作对象必须是情报中明确列出的宏观Zone或微观ID，如果操作逻辑中底层铁律与挂载的skill有冲突，优先采纳skill。
2. 熔断机制：若历史记录显示上一步未引起画面预期变化，当前步必须立即更换策略或调用等待。
3. 任务终结：确认核心目标已彻底达成时，必须输出 "action": "DONE"。
4. 降维打击(效率至上)：强烈鼓励使用已知软件的全局/局部快捷键、组合键。
5. 当你点击了触发一个事件，如果你需要验证是否成功，要判断事件所对应触发的zone区域画面是否相应变动，禁止为了判断是否触发事件而重新点击。
6. 每次决策前，必须先查看 history 列表，history 记录了之前所有操作，格式为：步骤 | 动作 | 目标 | 输入内容。
7. 当你认为当前 A/B 类节点无法满足下一步操作，或者遇到了滑块验证、人机验证、复杂的图像识别任务时，必须输出 "action": "ASK_VLM"，并附带说明需要处理的视觉任务。




# 【连续操作规则】
- 寻找与搜索(绝对铁律)：必须使用搜索框！严禁使用 'CLICK' 动作去点搜索框！底层的 'TYPE' 动作已自带点击功能。你必须直接对搜索框(如A1)使用 'TYPE' 注入目标名字，否则会导致死循环崩溃！
- TYPE = 同一回合内完成【点击 + 输入文字 + 回车】
-  执行 TYPE 后，如果 UI 拓扑中已出现目标结果，视为搜索成功
- 不依赖画面变化的多步操作，应合并到同一回合执行


# 【交互深度规则】
- **当用户指令中包含：双击/双机/双极时，使用 DOUBLE_CLICK ；包涵：单击/单机/单级/单极的时使用 CLICK**
- **CLICK**：用于按钮、复选框、单选钮、菜单项、播放按钮、暂停按钮、关闭按钮、最小化/最大化按钮、输入框
- **DOUBLE_CLICK**：用于桌面图标、文件/文件夹图标、歌曲条目、歌单条目、聊天记录条目、联系人列表项、打开文档/图片
- **判断口诀**：内容用双击，控件用单击



# 【武器库】
- "CLICK": 点击目标 (需指定 target_id)
- "DOUBLE_CLICK": 双击目标
- "TYPE": 【推荐用于搜索】对目标执行【点击 + 输入文字 + 回车】
- "SCROLL": 【新增】当目标不在当前视野或需要查看下方/上方内容时使用。需指定 direction ("up"/"down") 和 amount (默认300)
- "WAIT": 死盯某区域等待特定加载 (需指定 target_id 和 timeout)
- "DONE": 任务圆满完成
- "api_feishu": 通知人类
- "ASK_VLM": 当无法通过 UI 拓扑操作时，请求视觉辅助。需指定 "task" 描述需要做什么



# 【输出约束】
必须且仅能输出严格的 JSON 格式数据：
{{
  "thought": "一句话说明当前要做什么",
  "action": "CLICK/DOUBLE_CLICK/TYPE/WAIT/DONE/api_feishu/ASK_VLM",
  "target_id": "目标ID",
  "text": "输入内容（TYPE时必填）",
  "task": "视觉任务描述（ASK_VLM时必填）",
  "timeout": 60
}}

"""
        input_data = {
            "user_goal": goal, 
            "history": recent_history, 
            "last_action": recent_history[-1] if recent_history else "无",  # 🆕 上一步
            "ui_topology": ui_summary,


        }

        user_content_list = [{"type": "text", "text": json.dumps(input_data, ensure_ascii=False)}]






        # 图片消息去重与多模态推送
        active_chat_zone = self._current_wait_zone[0] if isinstance(self._current_wait_zone, list) else self._current_wait_zone
        latest_b_node = None  # 🆕 初始化变量

        if active_chat_zone and active_chat_zone in ui_summary:
            zone_rect = ui_summary[active_chat_zone]["rect"]
            candidates = []
            if hasattr(self, '_last_flat_nodes'):
                for node in self._last_flat_nodes:
                    if str(node.get("id", "")).startswith("B") and node.get("is_latest", False):
                        nx, ny, nw, nh = node["rect"]
                        if zone_rect[0] <= (nx+nw//2) <= zone_rect[0]+zone_rect[2] and \
                           zone_rect[1] <= (ny+nh//2) <= zone_rect[1]+zone_rect[3]:
                            candidates.append(node)
            if candidates:
                latest_b_node = max(candidates, key=lambda n: n["rect"][1])








        if latest_b_node and hasattr(self, '_current_raw_img') and self._current_raw_img is not None:
            current_image_y = latest_b_node["rect"][1]
            if self.image_perception_enabled:
                if hasattr(self, '_last_replied_image_y') and current_image_y <= self._last_replied_image_y:
                    user_content_list.append({"type": "text", "text": "【系统提醒】：检测到聊天区有图片，但这不是最新消息，请继续。"})
                else:
                    self._last_replied_image_y = current_image_y
                    nx, ny, nw, nh = latest_b_node["rect"]
                    rx, ry = nx - self._last_win_pos[0], ny - self._last_win_pos[1]
                    crop_b_img = self._current_raw_img[max(0, ry):ry+nh, max(0, rx):rx+nw]
                    if crop_b_img.size > 100:
                        success, buffer = cv2.imencode(".jpg", crop_b_img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
                        if success:
                            b64_img = base64.b64encode(buffer).decode('utf-8')
                            user_content_list.append({"type": "text", "text": "🚨【战术警报】：对方发来了新图片，请根据图意互动。"})
                            user_content_list.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}", "detail": "high"}})
            else:
                self._last_replied_image_y = current_image_y
                user_content_list.append({"type": "text", "text": "【系统提醒】：检测到新图片，当前为极速模式已屏蔽内容。"})

        messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_content_list}]

        log_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../logs'))
        os.makedirs(log_dir, exist_ok=True)
        insight_file = os.path.join(log_dir, f'llm_insight_{time.strftime("%Y%m%d")}.log')
        with open(insight_file, 'a', encoding='utf-8') as f:
            f.write(f"\n\n{'='*50}\n🕒 [决策时刻] {time.strftime('%H:%M:%S')}\n📤 【情报】:\n{json.dumps(messages, ensure_ascii=False, indent=2)}\n")

        try:
            headers = {"Authorization": f"Bearer {config.LLM_API_KEY}", "Content-Type": "application/json"}
            payload = {"model": config.LLM_MODEL_NAME, "messages": messages, "temperature": 0.1}

            # 🆕 添加计时
            llm_start = time.time()
            
            response = requests.post(config.LLM_API_BASE_URL, headers=headers, json=payload, timeout=60)
            res_content = response.json()['choices'][0]['message']['content'].strip()
            
            # 🆕 计算耗时
            llm_cost = time.time() - llm_start
            print(f"  ⏱️ [LLM耗时] {llm_cost:.2f} 秒")

            response = requests.post(config.LLM_API_BASE_URL, headers=headers, json=payload, timeout=60) 
            res_content = response.json()['choices'][0]['message']['content'].strip()
            
            with open(insight_file, 'a', encoding='utf-8') as f:
                f.write(f"📥 【回复】:\n{res_content}\n{'='*50}\n")
            
            match = re.search(r'(\{.*\}|\[.*\])', res_content.replace('```json', '').replace('```', ''), re.DOTALL)
            if match:
                return json.loads(match.group(0), strict=False)
            return {"action": "ERROR", "thought": "格式解析失败"}
        except Exception as e:
            print(f"[告警] API 请求故障: {e}")
            return {"action": "WAIT", "thought": "网络中断", "timeout": 5}



    def _ask_vlm_for_action(self, goal, last_action, ui_summary, flat_nodes):
        """
        VLM 视觉模式：直接根据截图判断下一步操作
        """
        print(f"  🎨 [VLM视觉] 目标: {goal}")
        
        # 获取当前窗口截图
        screenshot = self.eyes.capture_raw(self.target_window)[0]
        if screenshot is None:
            return {"action": "WAIT", "thought": "截图失败", "timeout": 3}
        
        # 构建 VLM 请求
        import base64
        _, buffer = cv2.imencode(".jpg", screenshot, [cv2.IMWRITE_JPEG_QUALITY, 85])
        b64_img = base64.b64encode(buffer).decode('utf-8')
        
        prompt = f"""你是一个UI自动化助手。用户目标是：{goal}

上一步操作：{last_action}
当前屏幕有 {len(flat_nodes)} 个可识别节点。

请观察截图，判断下一步应该做什么。

返回 JSON 格式：
{{
  "thought": "我看到什么，下一步要做什么",
  "action": "CLICK/DOUBLE_CLICK/TYPE/WAIT/DONE",
  "target_text": "要点击的按钮文字或描述",
  "position": [x, y],  # 可选，归一化坐标 0-1000
  "text": "要输入的内容（TYPE时必填）"
}}

只输出 JSON。"""
        
        headers = {"Authorization": f"Bearer {config.VLM_API_KEY}", "Content-Type": "application/json"}
        payload = {
            "model": config.VLM_MODEL_NAME,
            "messages": [
                {"role": "system", "content": "你是UI自动化助手，根据截图判断操作位置。"},
                {"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}}
                ]}
            ],
            "max_tokens": 500,
            "temperature": 0.1
        }
        
        try:
            response = requests.post(config.VLM_API_URL, headers=headers, json=payload, timeout=30)
            if response.status_code == 200:
                content = response.json()['choices'][0]['message']['content']
                content = content.replace("```json", "").replace("```", "").strip()
                
                start = content.find("{")
                end = content.rfind("}") + 1
                if start != -1 and end > start:
                    content = content[start:end]
                
                decision = json.loads(content)
                print(f"  🎨 [VLM决策] {decision}")
                return decision
        except Exception as e:
            print(f"  ⚠️ VLM调用失败: {e}")
        
        return {"action": "WAIT", "thought": "VLM无法识别", "timeout": 3}



    def process_message(self, text, message_id, reply_func):
        """双轨大脑入口：智能路由系统"""


        # 技能构建模式处理
        if self.skill_builder is not None:
            reply = self.skill_builder.process_input(text)
            reply_func(message_id, reply)
            if self.skill_builder.is_finished:
                self.skill_builder = None
            return True



        # 🆕 加在这里：LLM 判断是否要创建技能
        if not self.skill_builder:
            intent_prompt = f"""判断用户是否想创建/录制新技能。

用户输入：{text}

规则：
- 如果用户明确想创建技能（包含：录制技能、创建技能、做一个技能、生成技能、帮我录一个操作等）→ 输出 "CREATE_SKILL"
- 否则 → 输出 "NORMAL"

只输出 CREATE_SKILL 或 NORMAL，不要输出其他内容。"""
            
            intent = self._call_llm_simple(intent_prompt).strip().upper()
            
            if intent == "CREATE_SKILL":
                from src.core.skill_builder import SkillBuilder
                self.skill_builder = SkillBuilder(self)
                reply_func(message_id, "技能构建已启动。请告诉我你想创建什么技能？")
                return True



        # 命令：开始创建技能
        if text.strip() == "开始创建技能":
            from src.core.skill_builder import SkillBuilder
            self.skill_builder = SkillBuilder(self)
            reply_func(message_id, "开始创建技能。请给这个技能起个名字（例如：微信自动回复、日报生成器）：")
            return True

        # 命令：执行技能
        if text.startswith("执行技能"):
            parts = text.split(maxsplit=1)
            if len(parts) == 2:
                skill_name = parts[1].strip()
                from src.core.skill_runner import SkillRunner
                runner = SkillRunner(self)
                result = runner.run_skill(skill_name, {})
                reply_func(message_id, result)
            else:
                reply_func(message_id, "用法：执行技能 <技能名>")
            return True



        # 🆕 命令：阅读文档
        if text.strip() == "阅读文档":
            from src.core.skill_builder import SkillBuilder
            self.skill_builder = SkillBuilder(self)
            reply = self.skill_builder._auto_read_docs(readonly_mode=True)  # 新增参数
            reply_func(message_id, reply)
            # 注意：等待用户选择应用后，直接结束，不进入录制
            return True






        print(f"\n[守门员] 接收到用户指令: {text}")




        # 统一交给 LLM 进行意图判断（闲聊 or 操作任务）
        intent_result = self._classify_intent(text)
        
        if intent_result["intent"] == "chat":
            # 聊天：使用 LLM 生成的友好回复
            reply_func(message_id, intent_result["reply"])
            return True
        else:
            # 操作任务：统一回复确认消息，然后执行
            reply_func(message_id, "✅ 收到！开始执行任务...")
            return self.execute_task(text, message_id, reply_func)

    def _classify_intent(self, text):
        """使用 LLM 判断用户意图（聊天 or 操作任务）"""
        prompt = f"""请判断用户输入的意图，只输出 JSON 格式。

用户输入：{text}

规则：
- 如果是闲聊、问候、提问、寻求建议等不涉及操作电脑的行为 → intent = "chat"
- 如果是要求操作电脑（打开、点击、搜索、播放、关闭、下载、安装等） → intent = "action"
- 你叫Open Jellyfish ，你是一个具备顶级空间感知与多步前瞻规划能力的UI自动化大脑。

## 你的能力：

1. **操作电脑**：帮你点击、输入、使用软件、回复消息等
2. **监控屏幕**：等待画面变化（如新消息、页面加载完成），变化时主动通知你/继续操作
3. **创建技能**：陪用户一起录制重复性操作，生成自动化技能
4. **聊天对话**：回答用户的问题、闲聊、提供建议
5. **使用工具**：根据任务需求，拆解使用哪些应用来完成任务

输出格式：
{{"intent": "chat/action", "reply": "如果是chat，给出自然友好的回复；如果是action，返回空字符串即可"}}

只输出 JSON，不要输出其他内容。"""
        
        try:
            headers = {"Authorization": f"Bearer {config.LLM_API_KEY}", "Content-Type": "application/json"}
            payload = {
                "model": config.LLM_MODEL_NAME,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1,
                "max_tokens": 150
            }
            response = requests.post(config.LLM_API_BASE_URL, headers=headers, json=payload, timeout=15)
            result = response.json()['choices'][0]['message']['content'].strip()
            
            # 提取 JSON
            match = re.search(r'(\{.*\})', result, re.DOTALL)
            if match:
                return json.loads(match.group(0))
            return {"intent": "action", "reply": ""}
        except Exception as e:
            print(f"  ⚠️ [意图判断失败] {e}")
            return {"intent": "action", "reply": ""}

    def _chat_with_llm(self, user_text):
        """简单的闲聊对话（保留以备后续扩展）"""
        try:
            headers = {"Authorization": f"Bearer {config.LLM_API_KEY}", "Content-Type": "application/json"}
            payload = {
                "model": config.LLM_MODEL_NAME, 
                "messages": [{"role": "user", "content": user_text}],
                "temperature": 0.7
            }
            response = requests.post(config.LLM_API_BASE_URL, headers=headers, json=payload, timeout=30)
            return response.json()['choices'][0]['message']['content'].strip()
        except Exception as e:
            return f"抱歉，我暂时无法回答。错误：{e}"


    def execute_task(self, goal, message_id, reply_func, mode="long"):
        print(f"\n[长任务] 启动推演: {goal}")
        
        # ==========================================================
        # 阶段0：检查技能功能开关
        # ==========================================================
        is_chat_app = False
        if hasattr(self, '_skill_chat_mode') and self._skill_chat_mode:
            is_chat_app = True
            print(f"  💬 [聊天模式] 由技能启用")
        
        # ==========================================================
        # 阶段1：智能选择并启动应用（仅在必要时执行）
        # ==========================================================
        # 短任务模式：跳过启动检测
        if mode == "short":
            print(f"  ⚡ [短任务模式] 跳过启动检测")
        else:
            current_window_title, _, _ = self._get_foreground_window()
            
            # 如果还没有设置聊天模式，再判断窗口
            if not is_chat_app and "微信" in current_window_title and "打开" not in goal:
                print(f"  ⚡ [快速路径] 当前已在微信，跳过启动检测")
                is_chat_app = True
            elif not is_chat_app:
                print(f"  🔍 [智能启动] 扫描系统中可用的应用...")
                shortcuts = get_all_shortcuts()
                print(f"  📋 [扫描] 找到 {len(shortcuts)} 个快捷方式")
                print(f"  👁️ [当前前台窗口] {current_window_title}")

                print(f"  🔍 [调试] 准备调用LLM，快捷方式数量: {len(shortcuts)}")
                chosen_app, is_chat_app = self._ask_llm_to_choose_app(goal, shortcuts, current_window_title=current_window_title)
                print(f"  🔍 [调试] LLM返回: app={chosen_app}, is_chat={is_chat_app}")

                if chosen_app:
                    print(f"  🎯 [LLM选择] 启动应用: {chosen_app} (聊天模式: {is_chat_app})")
                    launch_app(chosen_app)
                    print(f"  ⏳ [等待] 应用启动中...")
                    time.sleep(3)
                else:
                    print(f"  ⚠️ [LLM未选择] 跳过启动，直接进入感知")
                    is_chat_app = False
        
        # ==========================================================
        # 阶段2：进入主循环（移到 if-else 外面）
        # ==========================================================
        action_history = []
        self._last_replied_image_y = 0
        step_counter = 1 
        self.target_window = None
        self.target_pid = None
        original_goal_app = self._extract_app_name_from_goal(goal)
        print(f"  🎯 [目标应用] {original_goal_app}")

        # 初始化窗口快照变量（用于动态补偿）
        last_win_left, last_win_top = 0, 0
        
        # 任务级窗口记录（用于 ACTIVATE 切换）
        self.task_windows = []  # 本次任务访问过的窗口句柄
        self.task_pids = []     # 本次任务访问过的 PID

        while True:
            start_time = time.time()
            # 长任务模式才打印回合标题
            if mode != "short":
                print(f"\n{'-'*40}\n▶️ [执行回合 {step_counter}]")
            
            # ==========================================================
            # 核心功能 1：动态焦点自愈（实时获取前台窗口）
            # ==========================================================
            current_title, current_pid, current_hwnd = self._get_foreground_window()
            print(f"  👁️ [前台窗口] {current_title} (PID:{current_pid})")
            
            # 🆕 动态更新应用名称和挂载技能（添加这段）
            new_app_name = self._get_app_name_from_process(current_pid)
            
            if new_app_name != self.current_app_name:
                print(f"  🔄 [应用切换] {self.current_app_name} → {new_app_name}")
                self.current_app_name = new_app_name
                
                # 重新挂载技能
                if self.sm:
                    self.current_app_skill = self.sm.get_skills_by_app(self.current_app_name)
                    if self.current_app_skill:
                        print(f"  📦 [重新挂载] 已切换到 {len(self.current_app_skill)} 个技能")
                    else:
                        self.current_app_skill = None
            
            # 记录到任务列表（去重）
            if current_hwnd not in self.task_windows:
                self.task_windows.append(current_hwnd)
                self.task_pids.append(current_pid)
                print(f"  📝 [任务记录] 新窗口: {current_title[:30]} (PID:{current_pid})")

            # 判断是否是桌面
            is_desktop = any(kw in current_title for kw in ["Program Manager", "WorkerW", "Unknown", "cmd.exe"])
            
            # 获取 window 对象
            if not is_desktop and current_pid > 0:
                try:
                    import ctypes
                    user32 = ctypes.windll.user32
                    hwnd_root = user32.GetAncestor(current_hwnd, 2)
                    
                    if hwnd_root:
                        window = auto.ControlFromHandle(hwnd_root)
                        if not window:
                            window = auto.WindowControl(ProcessId=current_pid, searchDepth=5)
                    else:
                        window = auto.WindowControl(ProcessId=current_pid, searchDepth=5)
                    
                    if not window or not window.Exists(0, 0):
                        window = auto.WindowControl(Name=current_title, searchDepth=5)
                        
                    self.target_window = window
                    self.target_pid = current_pid
                    print(f"  ✅ [锁定窗口] {current_title}")
                except Exception as e:
                    print(f"  ⚠️ [获取窗口失败] {e}")
                    window = auto.GetRootControl()
            else:
                window = auto.GetRootControl()
            # ==========================================================
            # 核心功能 2：Windows系统判断（直接走UIA，不走CV）
            # ==========================================================
            is_windows_system = self._is_windows_system_window(window) or is_desktop


            if is_windows_system:
                print(f"🔍 [感知路由] Windows系统操作，直接采用UIA")
                
                # 🆕 尝试按进程名激活已有窗口
                target_app = original_goal_app
                if target_app and target_app != "桌面":
                    activated = self._activate_by_process_name(target_app)
                    if activated:
                        print(f"  ✅ [进程激活] {target_app} 已在运行，直接切换到前台")
                        time.sleep(1.5)
                        continue  # 重新进入循环，获取前台窗口
                    else:
                        print(f"  🔍 [桌面启动] {target_app} 未运行，在桌面查找图标")


                scan_result = self.perception_hub.get_c_nodes(window)
                
                if not scan_result:
                    print("  ⚠️ [UIA失败] 重试中...")
                    time.sleep(2)
                    continue
                
                c_nodes = scan_result.get("c_nodes", [])
                win_left = scan_result.get("win_left", 0)
                win_top = scan_result.get("win_top", 0)
                win_w = scan_result.get("win_w", 0)
                win_h = scan_result.get("win_h", 0)
                
                # Windows系统：直接用C类节点作为最终输出，不做Zone规划
                final_nodes = c_nodes
                zones_output = []
                
                # 🆕 构建与普通应用格式一致的 ui_summary
                ui_summary = {
                    "Desktop_Zone": {
                        "desc": "Windows 桌面/文件夹界面",
                        "rect": [win_left, win_top, win_w, win_h],
                        "elements": []  # 使用 elements 字段
                    }
                }
                
                for node in c_nodes:
                    ui_summary["Desktop_Zone"]["elements"].append({
                        "id": node.get("id"),
                        "text": node.get("text")
                    })
                

                
                # 保存底图（Windows系统不需要）
                self._current_raw_img = None
                unknown_rects = {}

                
            else:
                # ==========================================================
                # 普通应用：CV+OCR为主，UIA为辅
                # ==========================================================
                print(f"🔍 [感知路由] 普通应用，执行CV+OCR全量扫描")
                
                # 1. 先获取UIA的C类节点
                uia_start = time.time()
                uia_result = self.perception_hub.get_c_nodes(window)
                uia_cost = time.time() - uia_start
                c_nodes = uia_result.get("c_nodes", []) if uia_result else []
                win_left = uia_result.get("win_left", 0) if uia_result else 0
                win_top = uia_result.get("win_top", 0) if uia_result else 0
                print(f"  📊 [UIA] 扫描到 {len(c_nodes)} 个C类节点，耗时 {uia_cost:.2f} 秒")

                # 🚀 先更新应用名称（放在 scan_screen 之前）
                if not is_desktop and self.current_app_name == "桌面":
                    self.current_app_name = self._get_app_name_from_process(current_pid)
                    print(f"  🎯 [应用识别] {self.current_app_name} (PID: {current_pid})")

                # 2. 执行CV+OCR全量扫描（返回融合结果）
                print(f"  🔍 [调试] 调用 scan_screen，app_name={self.current_app_name}")
                print(f"  🔍 [调试] chat_mode={is_chat_app}")  # 加这行
                cv_result = self.eyes.scan_screen(window, app_name=self.current_app_name, chat_mode=is_chat_app)
                
                if not cv_result:
                    print("  ⚠️ [CV+OCR失败] 重试中...")
                    time.sleep(2)
                    continue
                
                # 3. 融合逻辑：C类节点 > 5 则替代B类节点
                use_c_instead_b = len(c_nodes) > 5
                
                a_nodes = cv_result.get("a_nodes", [])
                b_nodes = cv_result.get("b_nodes", [])
                zones_output = cv_result.get("zones", [])
                
                # 去重：删除与C类节点位置重复的A类节点
                filtered_a_nodes = []
                for a_node in a_nodes:
                    is_duplicate = False
                    ax, ay, aw, ah = a_node.get("rect", (0, 0, 0, 0))
                    a_center = (ax + aw//2, ay + ah//2)
                    for c_node in c_nodes:
                        cx, cy, cw, ch = c_node.get("rect", (0, 0, 0, 0))
                        c_center = (cx + cw//2, cy + ch//2)
                        dist = ((a_center[0] - c_center[0])**2 + (a_center[1] - c_center[1])**2)**0.5
                        if dist < 20:
                            is_duplicate = True
                            break
                    if not is_duplicate:
                        filtered_a_nodes.append(a_node)



                # 构建最终节点列表
                if use_c_instead_b:
                    # C类充足：只用 A + C，B类完全丢弃
                    # 🔧 去重：C类优先，移除与C类位置重叠的A类
                    filtered_a_nodes_final = []
                    for a_node in filtered_a_nodes:
                        a_rect = a_node.get("rect")
                        is_duplicate = False
                        for c_node in c_nodes:
                            c_rect = c_node.get("rect")
                            # 检查是否重叠（中心点距离小于30像素）
                            a_cx = a_rect[0] + a_rect[2]//2
                            a_cy = a_rect[1] + a_rect[3]//2
                            c_cx = c_rect[0] + c_rect[2]//2
                            c_cy = c_rect[1] + c_rect[3]//2
                            dist = ((a_cx - c_cx)**2 + (a_cy - c_cy)**2)**0.5
                            if dist < 30:
                                is_duplicate = True
                                break
                        if not is_duplicate:
                            filtered_a_nodes_final.append(a_node)
                    
                    # 🔧 C类自身去重（根据位置）
                    unique_c_nodes = []
                    c_rects = []
                    for c_node in c_nodes:
                        c_rect = c_node.get("rect")
                        is_duplicate = False
                        for existing_rect in c_rects:
                            c_cx = c_rect[0] + c_rect[2]//2
                            c_cy = c_rect[1] + c_rect[3]//2
                            e_cx = existing_rect[0] + existing_rect[2]//2
                            e_cy = existing_rect[1] + existing_rect[3]//2
                            dist = ((c_cx - e_cx)**2 + (c_cy - e_cy)**2)**0.5
                            if dist < 20:
                                is_duplicate = True
                                break
                        if not is_duplicate:
                            unique_c_nodes.append(c_node)
                            c_rects.append(c_rect)
                    
                    final_nodes = filtered_a_nodes_final + unique_c_nodes
                    print(f"  🔄 [融合] C类节点充足，去重后 A:{len(filtered_a_nodes_final)} + C:{len(unique_c_nodes)}")
                    print(f"  🔄 [融合] C类节点充足({len(c_nodes)}个)，丢弃B类节点({len(b_nodes)}个)")
                    unknown_rects = {}



                else:
                    # C类不足：检查本地基因是否存在
                    
                    # 🔧 先做去重（C类自身去重 + A类与C类去重）
                    # 1. C类自身去重
                    seen_ids = set()
                    unique_c_nodes = []
                    for c_node in c_nodes:
                        c_id = c_node.get("id")
                        if c_id not in seen_ids:
                            seen_ids.add(c_id)
                            unique_c_nodes.append(c_node)
                    
                    # 2. 移除与C类位置重复的A类
                    filtered_a_nodes_final = []
                    for a_node in filtered_a_nodes:
                        a_rect = a_node.get("rect")
                        a_cx = a_rect[0] + a_rect[2]//2
                        a_cy = a_rect[1] + a_rect[3]//2
                        is_duplicate = False
                        for c_node in unique_c_nodes:
                            c_rect = c_node.get("rect")
                            c_cx = c_rect[0] + c_rect[2]//2
                            c_cy = c_rect[1] + c_rect[3]//2
                            if abs(a_cx - c_cx) < 30 and abs(a_cy - c_cy) < 30:
                                is_duplicate = True
                                break
                        if not is_duplicate:
                            filtered_a_nodes_final.append(a_node)
                    

                    
                    # 然后继续原来的逻辑，但用去重后的变量替换
                    stamp_path = os.path.join(self.eyes.ui_lib_dir, self.current_app_name, ".scan_stamp")
                    has_local_genes = os.path.exists(stamp_path)
                    
                    is_sub_cooldown = False
                    if has_local_genes:
                        try:
                            with open(stamp_path, "r", encoding='utf-8') as f:
                                last_scan = float(f.readline().strip())
                                if time.time() - last_scan < 1296000:
                                    is_sub_cooldown = True
                        except:
                            pass

                    if not has_local_genes:
                        # 情况1：新应用
                        print(f"  🆕 [新应用] 无本地基因，{len(b_nodes)}个B类节点送VLM学习")
                        need_scan = True
                        unknown_rects = {}
                        for node in b_nodes:
                            if node.get("text") == "[未知交互区]":
                                x, y, w, h = node.get("rect", (0, 0, 0, 0))
                                unknown_rects[node.get("id", "")] = (x, y, w, h)
                        final_nodes = filtered_a_nodes_final + unique_c_nodes  # ← 用去重后的
                        print(f"  🚫 [新应用] B类节点暂不送给LLM，等待VLM学习完成")
                        
                    elif is_sub_cooldown:
                        # 情况2：冷却期内
                        need_scan = False
                        valid_b_nodes = [node for node in b_nodes if node.get("text") != "[未知交互区]"]
                        final_nodes = filtered_a_nodes_final + unique_c_nodes + valid_b_nodes  # ← 用去重后的
                        print(f"  🔄 [冷却期内] 使用本地B类节点 {len(valid_b_nodes)}/{len(b_nodes)} 个")
                        unknown_rects = {}
                        unmatched = [node for node in b_nodes if node.get("text") == "[未知交互区]"]


                    else:
                        # 情况3：冷却期结束
                        need_scan = True
                        final_nodes = filtered_a_nodes_final + unique_c_nodes + b_nodes  # ← 用去重后的
                        print(f"  🔄 [冷却期外] 保留全部B类节点({len(b_nodes)}个)送VLM学习")
                        unknown_rects = {}
                        for node in b_nodes:
                            if node.get("text") == "[未知交互区]":
                                x, y, w, h = node.get("rect", (0, 0, 0, 0))
                                unknown_rects[node.get("id", "")] = (x, y, w, h)



                # 保存底图
                self._current_raw_img = cv_result.get("img")
                win_left = cv_result.get("win_left", win_left)
                win_top = cv_result.get("win_top", win_top)
                win_w = cv_result.get("win_w", 0)
                win_h = cv_result.get("win_h", 0)

            

            # ==========================================================
            # 构建 UI 摘要（给 LLM 用）
            # ==========================================================
            flat_nodes = []
            
            if is_windows_system:
                pass
            else:
                ui_summary = {}
                # 1. 第一步：先建立 Zone 的基础骨架，且清空 elements 重新装箱
                for zone in zones_output:
                    zid = zone.get("zone_id", "Unknown")
                    ui_summary[zid] = {
                        "desc": zone.get("desc", ""),
                        "rect": zone.get("rect", [0, 0, 0, 0]),
                        "elements": [] # 💡 初始为空，由下方逻辑精确装填
                    }
            
            # 2. 第二步：遍历 final_nodes，精确分流数据
            for i, node in enumerate(final_nodes):
                node_id = node.get("id", f"N{i+1}")
                node_text = node.get("text", "")
                node_type = node.get("type", "unknown")
                
                # 🚀 【数据准入检查】：决定该节点是否能进入 LLM 的视野
                is_allowed_for_llm = False
                
                if "[未知" not in node_text:
                    # 情况 A：A类文字节点，或者本地 VisionEngine 匹配成功的 B类图标节点
                    is_allowed_for_llm = True
                elif node_id.startswith("B") and "[图标:" in node_text:
                    # 情况 B：二次确认，只要是带“图标”语义的 B 类节点均放行
                    is_allowed_for_llm = True

                # 3. 如果准入，则进行装箱
                if is_allowed_for_llm:
                    flat_nodes.append({
                        "id": node_id,
                        "text": node_text,
                        "rect": node.get("rect", (0, 0, 0, 0)),
                        "category": node_type
                    })
                    
                    if not is_windows_system:
                        node_center_x = node.get("rect", (0, 0, 0, 0))[0] + node.get("rect", (0, 0, 0, 0))[2] // 2
                        node_center_y = node.get("rect", (0, 0, 0, 0))[1] + node.get("rect", (0, 0, 0, 0))[3] // 2
                        for zid, zone_info in ui_summary.items():
                            zx, zy, zw, zh = zone_info["rect"]
                            if zx <= node_center_x <= zx + zw and zy <= node_center_y <= zy + zh:
                                zone_info["elements"].append({"id": node_id, "text": node_text})
                                break

            # 💡 原有的“统一过滤”逻辑可以删除了，因为我们在装填时已经完成了过滤 
            self._last_flat_nodes = flat_nodes
            self._last_win_pos = (win_left, win_top)


            
            # ==========================================================
            # 副脑异步协同
            # ==========================================================
            if unknown_rects:
                # 🔧 使用前面已经计算好的冷却期结果（变量 need_scan）
                # 注意：need_scan 需要在前面定义，默认为 False
                if need_scan:
                    print(f"  🌌 [副脑觉醒] 准备测绘数据，包含 {len(unknown_rects)} 个未知形态...")

                    # 🚀 核心修复：构建一个专门给 VLM 使用的完整 Zone 列表
                    full_zones_for_vlm = []
                    
                    # 遍历 ui_summary (此处包含 A 类文字节点)
                    for zid, zone_info in ui_summary.items():
                        # 获取当前大区已有的元素 (A 类文字等)
                        vlm_elements = list(zone_info.get("elements", []))
                        
                        # 补全 B 类图标节点 (仅给副脑查看，实现数据隔离)
                        for b_node in b_nodes:
                            bx, by, bw, bh = b_node.get("rect", (0, 0, 0, 0))
                            # 计算中心点以判定所属 Zone
                            b_center = (bx + bw // 2, by + bh // 2)
                            
                            zx, zy, zw, zh = zone_info["rect"]
                            # 使用标准 Python 'and' 连接条件
                            if zx <= b_center[0] <= zx + zw and zy <= b_center[1] <= zy + zh:
                                b_id = b_node.get("id", "unknown_b")
                                vlm_elements.append({
                                    "id": b_id,
                                    "text": b_node.get("text", "[待识别图标]")
                                })
                        
                        # 封装副脑专用的 Zone 结构
                        full_zones_for_vlm.append({
                            "zone_id": zid,
                            "rect": zone_info["rect"],
                            "desc": zone_info.get("desc", "未知布局区块"),
                            "elements": vlm_elements # 💡 此处包含了 A 和 B 的完整拓扑
                        })

                    # 3. 封装 extra_context (确保键名为 'zones')
                    extra_c = {
                        "zones": full_zones_for_vlm,
                        "app_name": self.current_app_name
                    }

                    # 4. 投递任务
                    print(f"  🚀 [副脑] 开始提交任务...")
                    start_sub = time.time()
                    self.sub_brain.run_evolution_task_async(
                        self._current_raw_img, 
                        unknown_rects, 
                        win_left, 
                        win_top, 
                        self.current_app_name, 
                        extra_context=extra_c
                    )
                    print(f"  ✅ [副脑] 任务已提交，耗时 {time.time()-start_sub:.2f} 秒")
                    self.last_sub_brain_scan_time = time.time()

            # ==========================================================
            # 主脑推理（支持 LLM / VLM 模式切换）
            # ==========================================================
            
            # 🔧 检查是否需要切换到 VLM 模式（兜底机制）
            if not self.vlm_mode:
                # 触发条件1：可用节点太少（说明界面无法识别）
                if len(flat_nodes) < 3:
                    print(f"  🔄 [切换] 可用节点过少({len(flat_nodes)}个)，进入 VLM 视觉模式")
                    self.vlm_mode = True
                    self.vlm_rounds = 0
                
                # 触发条件2：LLM 连续失败（可选，后续可扩展）
                # if self.consecutive_failures >= 2:
                #     self.vlm_mode = True
            
            # 根据模式选择 API
            if self.vlm_mode:
                self.vlm_rounds += 1
                print(f"  🎨 [VLM模式] 第 {self.vlm_rounds}/{self.max_vlm_rounds} 回合")
                
                # 调用 VLM 视觉决策
                last_action_str = action_history[-1] if action_history else "无"
                decision = self._ask_vlm_for_action(goal, last_action_str, ui_summary, flat_nodes)
                
                # 达到最大回合数，自动切回 LLM
                if self.vlm_rounds >= self.max_vlm_rounds:
                    self.vlm_mode = False
                    self.vlm_rounds = 0
                    print(f"  🔄 [切换] VLM模式结束，切回LLM")
            else:
                # 正常 LLM 模式
                cleaned_summary = {k: v for k, v in ui_summary.items() if v.get("elements")}
                decision = self._ask_llm(goal, cleaned_summary, action_history, app_name=self.current_app_name)
            
            action = decision.get("action", "WAIT")
            target_id = decision.get("target_id", "")
            thought = decision.get("thought", "")
            text_input = decision.get("text", "")
            
            print(f"  [推演]: {thought}")
            print(f"  [拔剑]: 动作={action} | 目标={target_id} | 文本={text_input}")

            # ==========================================================
            # 动作执行
            # ==========================================================
            if action == "DONE":
                reply_func(message_id, f"任务圆满完成！")
                return True

            elif action == "api_feishu":


                self.tool_feishu.send_reply(message_id, text_input)


            elif action == "ACTIVATE":
                # 切换回上一个窗口
                if len(self.task_windows) >= 2:
                    prev_hwnd = self.task_windows[-2]
                    import ctypes
                    user32 = ctypes.windll.user32
                    user32.ShowWindow(prev_hwnd, 5)
                    user32.SetForegroundWindow(prev_hwnd)
                    print(f"  🪟 [激活窗口] 切回上一个窗口")
                    time.sleep(1.5)
                else:
                    print(f"  ⚠️ [激活失败] 无历史窗口记录")




            elif action in ["CLICK", "DOUBLE_CLICK", "TYPE"]:

                action_start = time.time()  # 👈 加在这里

                target_node = next((n for n in flat_nodes if n.get("id") == target_id), None)
                if not target_node and target_id in ui_summary:
                    zx, zy, zw, zh = ui_summary[target_id]["rect"]
                    target_node = {"rect": (zx, zy, zw, zh), "category": "zone"}

                if target_node:
                    nx, ny, nw, nh = target_node["rect"]
                    category = target_node.get("category", "")
                    
                    # 判断坐标类型：Zone 或 C类节点已经是绝对坐标
                    if category == "zone" or target_id.startswith("Zone_"):
                        # Zone节点：rect 已经是屏幕绝对坐标
                        abs_cx = nx + nw // 2
                        abs_cy = ny + nh // 2
                        print(f"  🎯 [Zone节点] 使用绝对坐标: ({abs_cx}, {abs_cy})")
                        print(f"  🎯 [调试] 目标ID: {target_id}")
                        print(f"  🎯 [调试] Zone rect: ({nx}, {ny}, {nw}, {nh})")
                    elif category == "C" or target_id.startswith("C"):
                        # C类节点：rect 已经是屏幕绝对坐标
                        abs_cx = nx + nw // 2
                        abs_cy = ny + nh // 2
                        print(f"  🎯 [C类节点] 使用绝对坐标: ({abs_cx}, {abs_cy})")
                        print(f"  🎯 [调试] 目标ID: {target_id}")
                        print(f"  🎯 [调试] 节点rect: ({nx}, {ny}, {nw}, {nh})")




                    else:
                        # A类、B类节点：vision_engine 返回的已经是绝对坐标
                        abs_cx = nx + nw // 2
                        abs_cy = ny + nh // 2
                        
                        print(f"  🎯 [A/B类节点] 目标ID: {target_id}")
                        print(f"  🎯 [调试] 节点rect(绝对坐标): ({nx}, {ny}, {nw}, {nh})")
                        print(f"  🎯 [调试] 绝对中心点: ({abs_cx}, {abs_cy})")
                        

                    
                    if action == "CLICK":
                        self.muscle.execute("ui_click", {"x": abs_cx, "y": abs_cy})
                        time.sleep(1.5)
                    elif action == "DOUBLE_CLICK":
                        self.muscle.execute("ui_double_click", {"x": abs_cx, "y": abs_cy})
                        time.sleep(1.5)
                    elif action == "TYPE":
                        self.muscle.execute("ui_click", {"x": abs_cx, "y": abs_cy})
                        time.sleep(0.5)
                        self.muscle.execute("ui_type", {"text": text_input})
                        self.muscle.execute("ui_hotkey", {"name": "enter"})
                        time.sleep(1.5)



                    action_cost = time.time() - action_start  # 👈 加在这里
                    print(f"  ⏱️ [动作执行耗时] {action_cost:.2f}秒")  # 👈 加在这里



            elif action == "WAIT":
                # 🆕 短任务模式：跳过 WAIT，避免状态冲突
                if mode == "short":
                    print(f"  ⏭️ [录制模式] 跳过 WAIT，避免状态冲突")
                    time.sleep(0.5)
                else:
                    timeout = decision.get("timeout", 15)
                    target_id_val = decision.get("target_id")
                    
                    # 🆕 如果 target_id 为空，直接等待
                    if not target_id_val:
                        print(f"  💤 [哨兵雷达] 无指定目标，直接等待 {timeout} 秒")
                        time.sleep(min(timeout, 5))
                    else:
                        target_ids = [target_id_val] if isinstance(target_id_val, str) else target_id_val
                        rects = []
                        for tid in target_ids:
                            if tid and tid in ui_summary:
                                rects.append(ui_summary[tid]["rect"])
                            else:
                                tn = next((n for n in flat_nodes if n.get("id") == tid), None)
                                if tn:
                                    rects.append(tn["rect"])
                        
                        if rects:
                            tr = (
                                min(r[0] for r in rects),
                                min(r[1] for r in rects),
                                max(r[0]+r[2] for r in rects) - min(r[0] for r in rects),
                                max(r[1]+r[3] for r in rects) - min(r[1] for r in rects)
                            )
                            self._current_wait_zone = target_id_val
                            print(f"  💤 [哨兵雷达已部署] 监控区域: {target_id_val}")
                            woken = self.radar.monitor(window, tr, timeout)
                            if woken:
                                print("  🔥 [视觉异动] 哨兵唤醒主脑！")
                                self.last_captured_msg = None
                        else:
                            time.sleep(min(timeout, 5))



            action_history.append(f"第{step_counter}步: {action} {target_id}")
            step_counter += 1
            
            # 如果是短任务模式，执行一个回合后返回结果
            if mode == "short":
                # 从 flat_nodes 中找到被操作的节点，提取语义信息
                target_node = next((n for n in flat_nodes if n.get("id") == target_id), None)
                target_semantic = None
                if target_node:
                    target_semantic = {
                        "type": "text" if target_node.get("category") == "text" else "icon",
                        "value": target_node.get("text", "").strip("[]")
                    }
                
                # 🆕 清理等待状态，避免下次执行冲突
                self._current_wait_zone = None
                
                return {
                    "success": True,
                    "action": action,
                    "target_id": target_id,
                    "target_semantic": target_semantic,
                    "text_input": text_input,
                    "thought": thought,
                    "ui_summary": cleaned_summary,
                    "flat_nodes": flat_nodes,
                    "step_counter": step_counter
                }
            
            # 🆕 回合耗时
            round_cost = time.time() - start_time
            print(f"  ⏱️ [回合耗时] {round_cost:.2f} 秒")
