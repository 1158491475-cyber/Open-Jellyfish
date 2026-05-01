# -*- coding: utf-8 -*-
import uiautomation as auto
import time
import ctypes
import pyperclip
import pyautogui

# --------------------------------------------------
# 物理常量定义 (Windows Mouse Event Flags)
# --------------------------------------------------
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_WHEEL = 0x0800

class Motor:
    def __init__(self):
        print("🦾 [执行肌肉] V31.1 启元完全版已激活！(含完整热键+滚轮+拖拽)")
        auto.SetGlobalSearchTimeout(1)

    def _physical_move(self, x, y):
        """强制物理瞬移鼠标"""
        ctypes.windll.user32.SetCursorPos(int(x), int(y))
        time.sleep(0.05)

    def _physical_click(self, double=False):
        """硬件级鼠标微动模拟"""
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        if double:
            time.sleep(0.1)
            ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

    def _physical_scroll(self, amount):
        """硬件级滚轮电信号"""
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, int(amount), 0)

    def _physical_drag(self, x1, y1, x2, y2, duration=0.5):
        """高精物理拖拽"""
        self._physical_move(x1, y1)
        time.sleep(0.1)
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        
        steps = 20
        for i in range(steps + 1):
            curr_x = x1 + (x2 - x1) * i / steps
            curr_y = y1 + (y2 - y1) * i / steps
            self._physical_move(curr_x, curr_y)
            time.sleep(duration / steps)
            
        time.sleep(0.1)
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

    def _do_type(self, text):
        """🧬 物理伪装：剪贴板注入战术"""
        if not text:
            return
        try:
            pyperclip.copy(text)
            time.sleep(0.2)
            pyautogui.hotkey('ctrl', 'v')
            time.sleep(0.2)
        except Exception as e:
            print(f"    ❌ 注入失败: {e}")

    def execute(self, action, params):
        # 兼容性解包
        if action == "gui_tier0_ui":
            action = params.get("sub_action", "ui_click")

        target_name = params.get("name", "未知目标")
        x = params.get("x")
        y = params.get("y")
        text = params.get("text", "")
        
        # 智能动作修正
        if text and action == "ui_click":
            action = "ui_type"

        # ==========================================================
        # 1. 物理滚轮
        # ==========================================================
        if action == "ui_scroll":
            direction = params.get("direction", "down")
            amount = params.get("amount", 300)
            scroll_val = -amount if direction == "down" else amount
            self._physical_scroll(scroll_val)
            return f"✅ 物理滚轮向{direction}滚动 {amount} 单位"

        # ==========================================================
        # 2. 高精拖拽
        # ==========================================================
        elif action == "ui_drag":
            ex = params.get("end_x")
            ey = params.get("end_y")
            if x is not None and y is not None and ex is not None and ey is not None:
                self._physical_drag(x, y, ex, ey)
                return f"✅ 物理拖拽从 ({x},{y}) 到 ({ex},{ey})"
            return "❌ 拖拽缺乏坐标参数"

        # ==========================================================
        # 3. 智能热键解析（完整版，从 Motor 1.0 合并）
        # ==========================================================
        elif action == "ui_hotkey":
            raw_text = str(params.get("text") or params.get("name") or "").strip()
            lower_text = raw_text.lower()
            
            # 单键映射表
            single_keys = {
                "f1": "{F1}", "f2": "{F2}", "f3": "{F3}", "f4": "{F4}", "f5": "{F5}",
                "f6": "{F6}", "f7": "{F7}", "f8": "{F8}", "f9": "{F9}", "f10": "{F10}",
                "f11": "{F11}", "f12": "{F12}", "enter": "{Enter}", "esc": "{Esc}", 
                "tab": "{Tab}", "delete": "{Delete}", "backspace": "{Backspace}", 
                "space": "{Space}", "up": "{Up}", "down": "{Down}", "left": "{Left}", 
                "right": "{Right}", "home": "{Home}", "end": "{End}", "pgup": "{PgUp}",
                "pgdn": "{PgDn}", "printscreen": "{PrintScreen}", "scrolllock": "{ScrollLock}",
                "pause": "{Pause}", "numlock": "{NumLock}", "capslock": "{CapsLock}"
            }
            
            if lower_text in single_keys:
                send_str = single_keys[lower_text]
            else:
                send_str = raw_text
                # 修饰符映射
                modifiers = {
                    "win+": "{Win}", "ctrl+": "{Ctrl}", "alt+": "{Alt}", "shift+": "{Shift}",
                    "Win+": "{Win}", "Ctrl+": "{Ctrl}", "Alt+": "{Alt}", "Shift+": "{Shift}"
                }
                for mod_in, mod_out in modifiers.items():
                    send_str = send_str.replace(mod_in, mod_out)
                    
            try:
                auto.SendKeys(send_str)
                return f"✅ 执行热键: {raw_text} (转码: {send_str})"
            except Exception as e:
                return f"❌ 热键执行失败: {raw_text}, 错误: {e}"

        # ==========================================================
        # 4. 焦点盲打模式（无坐标）
        # ==========================================================
        if x is None or y is None:
            if action == "ui_type":
                self._do_type(text)
                return f"✅ 焦点盲打注入: {text}"
            return f"❌ 缺乏坐标参数，无法定位 [{target_name}]"

        # ==========================================================
        # 5. 带坐标的物理打击
        # ==========================================================
        if action == "ui_click":
            self._physical_move(x, y)
            should_double = ("[图标:" in target_name or 
                            "Program Manager" in str(target_name) or
                            "桌面" in str(target_name))
            self._physical_click(double=should_double)
            return f"✅ 物理{'双' if should_double else '单'}击 [{target_name}] 成功"

        elif action == "ui_double_click":
            self._physical_move(x, y)
            self._physical_click(double=True)
            return f"✅ 物理双击 [{target_name}] 成功"

        elif action == "ui_type":
            self._physical_move(x, y)
            self._physical_click(double=False)
            time.sleep(0.2)
            self._do_type(text)
            return f"✅ 物理点击 [{target_name}] 并注入文本: {text}"

        return f"❓ 未知动作: {action}"