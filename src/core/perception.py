# -*- coding: utf-8 -*-
import uiautomation as auto
from collections import Counter


class SpatialPerceptionHub:
    """
    UIA辅助感知模块
    职责：只输出C类节点（边框、标题栏、菜单栏、按钮等固定控件）
    用于在C类节点充足时替代B类节点，节省token
    """

    def __init__(self):
        # 黑名单：只过滤真正无意义的类型
        self.blacklist_types = [
            "ImageControl",      # 纯图片
            "ScrollBarControl",  # 滚动条
            "ThumbControl",      # 滑块按钮
            "ToolTipControl",    # 提示框
            "MenuBarControl",    # 菜单栏容器
            "StatusBarControl",  # 状态栏
            "TitleBarControl"    # 标题栏
        ]

    def _is_garbage_node(self, name):
        """拦截垃圾节点"""
        if not name:
            return False
        
        t = name.strip()
        
        if t.lower() in ["none", "null", "undefined", "图标", "container", "layout", "未知"]:
            return True
        
        if len(t) == 1:
            return True
        
        if t.startswith('[') and t.endswith(']'):
            return True
        
        if t in ['-', '.', '..', '...', '·', '•']:
            return True
        
        return False

    def _filter_duplicate_buttons(self, api_nodes):
        """过滤重复的 [Button] 节点，超过4个全部删除"""
        button_texts = [node["text"] for node in api_nodes 
                       if node["text"].startswith('[') and node["text"].endswith(']')]
        button_counts = Counter(button_texts)
        high_freq_buttons = {text for text, count in button_counts.items() if count > 4}
        
        return [node for node in api_nodes if node["text"] not in high_freq_buttons]

    def _is_valuable_node(self, name, ctrl_type):
        """判断节点是否值得保留"""
        if ctrl_type in self.blacklist_types:
            return False
        if self._is_garbage_node(name):
            return False
        return True

    def get_c_nodes(self, window_control):
        """
        获取UIA的C类节点（边框、标题栏、菜单栏、按钮等固定控件）
        
        参数：
            window_control: UIA窗口对象
        
        返回：
            {
                "c_nodes": [
                    {
                        "id": "C1",
                        "text": "按钮名称",
                        "rect": [x, y, w, h],  # 屏幕绝对坐标
                        "type": "ButtonControl"
                    },
                    ...
                ],
                "win_left": int,
                "win_top": int,
                "win_w": int,
                "win_h": int
            }
            如果失败返回 None
        """
        if not window_control:
            return None

        try:
            win_rect = window_control.BoundingRectangle
            win_w = win_rect.width()
            win_h = win_rect.height()
            win_left = win_rect.left
            win_top = win_rect.top
        except:
            return None

        api_nodes = self._extract_uia_nodes(window_control, win_w, win_h, win_rect)
        
        if not api_nodes:
            return {
                "c_nodes": [],
                "win_left": win_left,
                "win_top": win_top,
                "win_w": win_w,
                "win_h": win_h
            }

        api_nodes = self._filter_duplicate_buttons(api_nodes)

        c_nodes = []
        for idx, node in enumerate(api_nodes):
            node_id = f"C{idx + 1}"
            c_nodes.append({
                "id": node_id,
                "text": node["text"],
                "rect": node["rect"],
                "type": node["type"]
            })

        return {
            "c_nodes": c_nodes,
            "win_left": win_left,
            "win_top": win_top,
            "win_w": win_w,
            "win_h": win_h
        }








    def _extract_uia_nodes(self, window, win_w, win_h, win_rect):
        """提取UIA节点（时间限制版 + 位置去重）"""
        if not window:
            return []
        
        import time
        api_nodes = []
        seen_positions = set()  # 🔧 用于位置去重
        
        MAX_SCAN_TIME = 0.8
        start_time = time.time()
        
        try:
            for control, depth in auto.WalkControl(window, maxDepth=18):
                if time.time() - start_time > MAX_SCAN_TIME:
                    print(f"  ⚡ [UIA时间限制] 已达 {MAX_SCAN_TIME} 秒，停止扫描（深度{depth}层，节点{len(api_nodes)}个）")
                    break
                
                if depth == 0:
                    continue
                
                rect = control.BoundingRectangle
                w, h = rect.width(), rect.height()
                if w <= 5 or h <= 5:
                    continue

                rel_x = rect.left - win_rect.left
                rel_y = rect.top - win_rect.top
                
                name = getattr(control, 'Name', '') or ''
                name = name.strip()
                ctrl_type = control.ControlTypeName

                if self._is_valuable_node(name, ctrl_type):
                    area_ratio = (w * h) / (win_w * win_h)
                    if area_ratio > 0.7 or area_ratio < 0.0005:
                        continue

                    # 🔧 位置去重：计算格子位置（20x20像素网格）
                    grid_x = rel_x // 20
                    grid_y = rel_y // 20
                    grid_key = (grid_x, grid_y, ctrl_type)
                    
                    if grid_key in seen_positions:
                        continue  # 同一个位置已有相同类型的节点，跳过
                    seen_positions.add(grid_key)

                    if ctrl_type == "EditControl":
                        display_text = "[搜索框]"
                    elif name:
                        display_text = name.split("\n")[0].strip()[:30]
                    else:
                        display_text = f"[{ctrl_type.replace('Control', '')}]"


                    # 🔧 新增：超过5个汉字的文本跳过（大概率不是按钮）
                    chinese_chars = len([c for c in display_text if '\u4e00' <= c <= '\u9fff'])
                    if chinese_chars > 5:
                        continue


                    abs_rect = (rel_x + win_rect.left, rel_y + win_rect.top, int(w), int(h))
                    
                    api_nodes.append({
                        "text": display_text,
                        "rect": abs_rect,
                        "type": ctrl_type
                    })
                        
        except Exception as e:
            print(f"    ⚠️ [UIA探测中断]: {e}")
        
        elapsed = time.time() - start_time
        print(f"  ⏱️ [UIA扫描] 节点 {len(api_nodes)} 个，耗时 {elapsed:.2f}秒")
        return api_nodes