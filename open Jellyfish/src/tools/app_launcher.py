# -*- coding: utf-8 -*-
"""
应用启动工具
提供：查询快捷方式、启动应用、激活窗口
"""

import os
import subprocess
import psutil
import win32com.client
import win32gui
import win32process
import ctypes
import winreg


class AppLauncher:
    """应用启动工具"""
    
    def __init__(self):
        user32 = ctypes.windll.user32
    
    def get_all_shortcuts(self):
        """获取所有快捷方式名称列表"""
        shortcuts = []
        search_paths = [
            os.path.join(os.environ['USERPROFILE'], 'Desktop'),
            os.path.join(os.environ['PUBLIC'], 'Desktop'),  # 公共桌面
            os.path.join(os.environ['APPDATA'], 'Microsoft', 'Windows', 'Start Menu', 'Programs'),
            os.path.join(os.environ['PROGRAMDATA'], 'Microsoft', 'Windows', 'Start Menu', 'Programs'),
        ]
        
        for path in search_paths:
            if os.path.exists(path):
                for f in os.listdir(path):
                    if f.endswith('.lnk'):
                        shortcuts.append(f.replace('.lnk', ''))
        return list(set(shortcuts))
    
    def launch_by_name(self, app_name):
        """根据应用名启动（通过快捷方式或进程名）"""
        # 1. 尝试通过快捷方式查找并启动
        exe_path = self._find_exe_path(app_name)
        if exe_path:
            # 检查是否已运行
            if self._activate_by_exe(exe_path):
                return True
            
            # 未运行，启动新实例
            try:
                subprocess.Popen(f'"{exe_path}"', shell=True)
                print(f"  ✅ 启动: {app_name}")
                return True
            except Exception as e:
                print(f"  ❌ 启动失败(快捷方式): {e}")
        
        # 2. 快捷方式找不到，尝试通过进程名直接启动
        if self._launch_by_process_name(app_name):
            return True
        
        print(f"  ❌ 无法启动: {app_name}")
        return False
    
    def _launch_by_process_name(self, app_name):
        """通过进程名直接启动应用（兜底方案）"""
        # 常见应用的进程名映射
        process_map = {
            "微信": "WeChat.exe",
            "WeChat": "WeChat.exe",
            "QQ音乐": "QQMusic.exe",
            "QQMusic": "QQMusic.exe",
            "网易云音乐": "cloudmusic.exe",
            "CloudMusic": "cloudmusic.exe",
            "钉钉": "DingTalk.exe",
            "DingTalk": "DingTalk.exe",
            "飞书": "Feishu.exe",
            "Feishu": "Feishu.exe",
        }
        
        # 尝试精确匹配
        process_name = process_map.get(app_name)
        if not process_name:
            # 尝试模糊匹配
            for key, value in process_map.items():
                if app_name.lower() in key.lower():
                    process_name = value
                    break
        
        if process_name:
            try:
                subprocess.Popen(process_name, shell=True)
                print(f"  ✅ 通过进程名启动: {app_name} ({process_name})")
                return True
            except Exception as e:
                print(f"  ❌ 进程名启动失败: {e}")
        
        # 最后尝试：直接用系统命令
        try:
            subprocess.Popen(f'start {app_name}', shell=True)
            print(f"  ✅ 通过系统命令启动: {app_name}")
            return True
        except:
            pass
        
        return False
    
    def activate_by_name(self, app_name):
        """激活已有窗口（不启动新实例）"""
        exe_path = self._find_exe_path(app_name)
        if exe_path:
            return self._activate_by_exe(exe_path)
        
        # 尝试通过进程名激活
        process_map = {
            "微信": "WeChat.exe",
            "WeChat": "WeChat.exe",
            "QQ音乐": "QQMusic.exe",
            "网易云音乐": "cloudmusic.exe",
            "钉钉": "DingTalk.exe",
            "飞书": "Feishu.exe",
        }
        process_name = process_map.get(app_name)
        if process_name:
            for proc in psutil.process_iter(['pid', 'name']):
                try:
                    if proc.info['name'].lower() == process_name.lower():
                        hwnd = self._get_hwnd_by_pid(proc.info['pid'])
                        if hwnd:
                            user32 = ctypes.windll.user32
                            user32.ShowWindow(hwnd, 5)
                            user32.SetForegroundWindow(hwnd)
                            return True
                except:
                    pass
        return False
    
    def _find_exe_path(self, app_name):
        """查找应用的可执行文件路径（通过快捷方式+注册表）"""
        # 1. 先尝试快捷方式
        search_paths = [
            os.path.join(os.environ['USERPROFILE'], 'Desktop'),
            os.path.join(os.environ['PUBLIC'], 'Desktop'),
            os.path.join(os.environ['APPDATA'], 'Microsoft', 'Windows', 'Start Menu', 'Programs'),
            os.path.join(os.environ['PROGRAMDATA'], 'Microsoft', 'Windows', 'Start Menu', 'Programs'),
        ]
        
        for path in search_paths:
            if not os.path.exists(path):
                continue
            for f in os.listdir(path):
                if f.endswith('.lnk') and app_name.lower() in f.replace('.lnk', '').lower():
                    lnk_path = os.path.join(path, f)
                    try:
                        shell = win32com.client.Dispatch("WScript.Shell")
                        shortcut = shell.CreateShortcut(lnk_path)
                        target = shortcut.TargetPath
                        if target and os.path.exists(target):
                            return target
                    except:
                        continue
        
        # 2. 从注册表查找已安装应用
        reg_paths = [
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths",
        ]
        
        for reg_path in reg_paths:
            try:
                key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path)
                for i in range(winreg.QueryInfoKey(key)[0]):
                    subkey_name = winreg.EnumKey(key, i)
                    if app_name.lower() in subkey_name.lower():
                        try:
                            subkey = winreg.OpenKey(key, subkey_name)
                            exe_path, _ = winreg.QueryValueEx(subkey, "")
                            if exe_path and os.path.exists(exe_path):
                                return exe_path
                        except:
                            pass
            except:
                pass
        
        return None
    
    def _activate_by_exe(self, exe_path):
        """激活已有进程"""
        exe_name = os.path.basename(exe_path).lower()
        user32 = ctypes.windll.user32
        
        for proc in psutil.process_iter(['pid', 'name']):
            try:
                if proc.info['name'].lower() == exe_name:
                    hwnd = self._get_hwnd_by_pid(proc.info['pid'])
                    if hwnd:
                        user32.ShowWindow(hwnd, 5)
                        user32.SetForegroundWindow(hwnd)
                        return True
            except:
                pass
        return False
    
    def _get_hwnd_by_pid(self, pid):
        """根据PID获取窗口句柄"""
        def enum_callback(hwnd, hwnds):
            if win32gui.IsWindowVisible(hwnd):
                _, found_pid = win32process.GetWindowThreadProcessId(hwnd)
                if found_pid == pid:
                    hwnds.append(hwnd)
        hwnds = []
        win32gui.EnumWindows(enum_callback, hwnds)
        return hwnds[0] if hwnds else None


# 单例
_app_launcher = None

def get_app_launcher():
    global _app_launcher
    if _app_launcher is None:
        _app_launcher = AppLauncher()
    return _app_launcher


# 便捷函数
def get_all_shortcuts():
    return get_app_launcher().get_all_shortcuts()

def launch_app(app_name):
    return get_app_launcher().launch_by_name(app_name)

def activate_app(app_name):
    return get_app_launcher().activate_by_name(app_name)