# -*- coding: utf-8 -*-
import cv2
import numpy as np
import time
from PIL import ImageGrab
import uiautomation as auto

class SentinelRadar:
    """
    独立哨兵模块 (低功耗雷达)
    负责在 LLM 下达 WAIT 指令时接管控制权，死盯指定 UI 区域。
    利用 OpenCV 帧差算法检测像素跳变，一旦发现新动态，立即唤醒主脑。
    """
    def __init__(self, check_interval=1.0, diff_threshold=0.015):
        """
        :param check_interval: 扫描间隔（秒），默认 1 秒扫一次，极其省电
        :param diff_threshold: 像素变化率阈值，默认 1.5% (防止光标闪烁引起的误报)
        """
        self.check_interval = check_interval
        self.diff_threshold = diff_threshold
        print("💂‍♂️ [哨兵雷达] 系统已上线，随时准备执行静默监控任务。")

    def _grab_gray_frame(self, bbox):
        """抓取指定绝对物理坐标的灰度图"""
        try:
            # bbox 格式: (left, top, right, bottom)
            screen = ImageGrab.grab(bbox=bbox, all_screens=True)
            # 转为灰度图，消除颜色渲染差异的干扰
            img = cv2.cvtColor(np.array(screen), cv2.COLOR_RGB2GRAY)
            return img
        except Exception as e:
            print(f"  ⚠️ [哨兵雷达] 抓帧失败: {e}")
            return None

    def calculate_diff(self, img1, img2, roi=None):
        """
        🚀 [核心算法] 计算两张图片之间的像素变化率
        用于主脑在正式休眠前的“回马枪”校验。
        """
        try:
            if img1 is None or img2 is None:
                return 0

            # 1. 如果指定了 ROI (监控大区)，则先裁剪再对比
            if roi:
                # roi 格式通常是 (x, y, w, h)
                rx, ry, rw, rh = [int(v) for v in roi]
                h1, w1 = img1.shape[:2]
                h2, w2 = img2.shape[:2]
                # 边界安全保护
                max_y = min(ry + rh, h1, h2)
                max_x = min(rx + rw, w1, w2)
                t1 = img1[ry:max_y, rx:max_x]
                t2 = img2[ry:max_y, rx:max_x]
            else:
                t1, t2 = img1, img2

            if t1.size == 0 or t2.size == 0:
                return 0

            # 2. 统一转为灰度图（如果传入的是彩色图）
            if len(t1.shape) == 3:
                t1 = cv2.cvtColor(t1, cv2.COLOR_BGR2GRAY)
            if len(t2.shape) == 3:
                t2 = cv2.cvtColor(t2, cv2.COLOR_BGR2GRAY)

            # 3. 尺寸对齐（防止因窗口微动导致的尺寸不一）
            if t1.shape != t2.shape:
                t2 = cv2.resize(t2, (t1.shape[1], t1.shape[0]))

            # 4. 计算绝对差值并二值化
            diff = cv2.absdiff(t1, t2)
            # 阈值 25 过滤环境光微颤，只保留显著跳变
            _, thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
            
            # 5. 计算变化占比
            changed_pixels = np.count_nonzero(thresh)
            return changed_pixels / thresh.size
            
        except Exception as e:
            print(f"  ❌ [雷达算法故障] calculate_diff 执行异常: {e}")
            return 0

    def monitor(self, window, target_zone_rect, timeout=60, base_frame=None):
        """
        开启死盯模式 (时空绝对同步版)
        """
        if not window:
            print("  ⚠️ [哨兵雷达] 丢失窗口目标，直接强制唤醒。")
            return False

        # 💡 target_zone_rect 已经是屏幕绝对物理坐标 (x, y, w, h)
        abs_x, abs_y, w, h = target_zone_rect
        
        # 获取当前窗口位置（修复原代码中 win_rect 未定义的 Bug）
        try:
            win_rect = window.BoundingRectangle
        except:
            print("  ⚠️ [哨兵雷达] 无法获取窗口矩形。")
            return False
        
        # 💡 抗边缘干扰：收缩 20 像素避开滚动条和输入框光标闪烁
        monitor_x, monitor_y = abs_x + 20, abs_y + 20
        monitor_w, monitor_h = max(10, w - 40), max(10, h - 40)
        
        bbox = (monitor_x, monitor_y, monitor_x + monitor_w, monitor_y + monitor_h)
        total_pixels = monitor_w * monitor_h

        # 2. 拍摄基准帧 (Base Frame)
        if base_frame is not None:
            # 将主脑看过的全屏底图裁剪出当前监控区的局部
            rel_x, rel_y = max(0, monitor_x - win_rect.left), max(0, monitor_y - win_rect.top)
            cropped_bgr = base_frame[rel_y:rel_y + monitor_h, rel_x:rel_x + monitor_w]
            if cropped_bgr.size > 0:
                base_img = cv2.cvtColor(cropped_bgr, cv2.COLOR_BGR2GRAY)
            else:
                base_img = self._grab_gray_frame(bbox)
        else:
            base_img = self._grab_gray_frame(bbox)
            
        if base_img is None:
            return False

        target_size = (base_img.shape[1], base_img.shape[0])
        print(f"👀 [哨兵雷达] 锁定监控坐标: {bbox} (宽{monitor_w}x高{monitor_h})")
        print(f"⏳ [哨兵雷达] 开始死盯，最长潜伏 {timeout} 秒...")
        
        start_time = time.time()

        # 3. 进入低功耗帧差死循环
        while (time.time() - start_time) < timeout:
            time.sleep(self.check_interval)
            
            current_img = self._grab_gray_frame(bbox)
            if current_img is None: 
                continue

            # 强制尺寸对齐
            if current_img.shape[:2] != (target_size[1], target_size[0]):
                current_img = cv2.resize(current_img, target_size, interpolation=cv2.INTER_AREA)

            # 核心帧差算法
            diff = cv2.absdiff(base_img, current_img)
            _, thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
            changed_pixels = np.count_nonzero(thresh)
            change_ratio = changed_pixels / total_pixels

            # 4. 动态唤醒判定
            if change_ratio > self.diff_threshold:
                print(f"🚨 [哨兵雷达] 警报！检测到敌情！区域像素发生剧烈跳变 (变化率: {change_ratio:.2%})！")
                print(f"🔥 [哨兵雷达] 立即唤醒主脑！")
                return True

        print(f"💤 [哨兵雷达] 潜伏超时 ({timeout}s)，未发现动态，唤醒主脑指示。")
        return False