# -*- coding: utf-8 -*-

import time
import cv2
import numpy as np
import os
import json
from PIL import ImageGrab
from src.core.vlm_sub_brain import VLMSubBrain  # 添加这一行

class VisionEngine:




    """
    终极视觉中枢 - V6 极速完美融合版
    融合老版完美 CV 空间切割 + 内存级基因缓存 + 飞桨 C++ 底层极速并发
    """
    def __init__(self):
        # 初始化副脑
        self.vlm_sub_brain = VLMSubBrain()

        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
        self.ui_lib_dir = os.path.join(project_root, 'data', 'ui_library', 'apps')
        
        # 💡 极速缓存池：不仅存图片，还存 ID 和位置基因
        self.template_cache = {}
        self.template_cache_time = {}
        self._current_raw_img = None 
        print("👁️ [视觉引擎] 空间拓扑架构已就绪，正在实时融合...")



    def _compute_phash(self, img):
        """计算感知哈希（pHash）"""
        if img is None or img.size == 0:
            return None
        # 统一缩放到 32x32
        img_resized = cv2.resize(img, (32, 32))
        # 转灰度
        if len(img_resized.shape) == 3:
            img_gray = cv2.cvtColor(img_resized, cv2.COLOR_BGR2GRAY)
        else:
            img_gray = img_resized
        # 计算哈希
        hash_str = ''
        for i in range(32):
            for j in range(32):
                if img_gray[i, j] >= img_gray.mean():
                    hash_str += '1'
                else:
                    hash_str += '0'
        return hash_str
    
    def _match_icons_by_hash(self, new_b_nodes, app_name, win_w=0, win_h=0):
        """
        通过图像哈希匹配新旧B类节点
        返回: matched_nodes (带ID和text), remaining_new_nodes (未匹配的新点)
        """
        if not new_b_nodes:
            return [], []
        
        # 加载本地基因库的图像和哈希
        app_dir = os.path.join(self.ui_lib_dir, app_name)
        json_path = os.path.join(app_dir, f"{app_name}_ui.json")
        
        if not os.path.exists(json_path):
            return [], new_b_nodes
        
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                gene_data = json.load(f)
        except:
            return [], new_b_nodes
        
        # 为每个本地基因预计算哈希（首次或缓存）
        local_icons = []
        for gene in gene_data:
            img_path = os.path.join(self.ui_lib_dir, gene["image_path"])
            if os.path.exists(img_path):
                img = cv2.imdecode(np.fromfile(img_path, dtype=np.uint8), cv2.IMREAD_COLOR)
                if img is not None:
                    hash_val = self._compute_phash(img)
                    local_icons.append({
                        "id": gene["element_id"],
                        "text": gene["text"],
                        "hash": hash_val,
                        "img": img
                    })
        
        if not local_icons:
            return [], new_b_nodes
        
        matched_nodes = []
        remaining_new_nodes = []
        
        for new_node in new_b_nodes:
            new_img = new_node.get("img")
            if new_img is None:
                remaining_new_nodes.append(new_node)
                continue
            
            new_hash = self._compute_phash(new_img)
            if new_hash is None:
                remaining_new_nodes.append(new_node)
                continue
            
            # 找最佳匹配
            best_match = None
            best_score = 0
            
            for local in local_icons:
                # 计算汉明距离
                score = sum(c1 != c2 for c1, c2 in zip(new_hash, local["hash"]))
                # 汉明距离越小越相似，转成相似度分数
                similarity = 1 - (score / len(new_hash))
                
                if similarity > best_score and similarity > 0.65:  # 阈值可调
                    best_score = similarity
                    best_match = local
            
            if best_match and best_score > 0.65:
                # 匹配成功，使用本地基因的ID和text，但使用新节点的坐标
                matched_nodes.append({
                    "id": best_match["id"],
                    "text": best_match["text"],
                    "rect": new_node["rect"],
                    "type": "cv_icon",
                    "color": (0, 0, 255),
                    "match_score": best_score
                })
            else:
                remaining_new_nodes.append(new_node)
        
        # 先返回哈希匹配的结果
        # return matched_nodes, remaining_new_nodes  # 注释掉原来的
        
        # 对哈希匹配失败的节点，尝试相对位置匹配
        if remaining_new_nodes and win_w > 0 and win_h > 0:
            # 🔧 收集已经匹配成功的ID
            used_ids = {node["id"] for node in matched_nodes}
            pos_matched, still_remaining = self._match_icons_by_position(
                remaining_new_nodes, app_name, win_w, win_h, used_ids
            )
            matched_nodes.extend(pos_matched)
            remaining_new_nodes = still_remaining

        
        return matched_nodes, remaining_new_nodes






    def _match_icons_by_position(self, remaining_nodes, app_name, win_w, win_h, used_ids=None):
        """
        相对位置匹配 + 多条件验证
        用于哈希匹配失败的节点
        """
        if not remaining_nodes:
            return [], []
        
        if used_ids is None:
            used_ids = set()
        
        # 加载本地基因库
        app_dir = os.path.join(self.ui_lib_dir, app_name)
        json_path = os.path.join(app_dir, f"{app_name}_ui.json")
        
        if not os.path.exists(json_path):
            return [], remaining_nodes
        
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                gene_data = json.load(f)
        except:
            return [], remaining_nodes
        
        # 收集本地基因的位置和尺寸信息
        local_icons = []
        for gene in gene_data:
            gene_id = gene["element_id"]
            if gene_id in used_ids:
                continue
            
            pos_ratio = gene.get("pos_ratio", None)
            rel_rect = gene.get("relative_rect", [0, 0, 0, 0])  # [x, y, w, h]
            
            if pos_ratio and len(pos_ratio) >= 2:
                local_icons.append({
                    "id": gene_id,
                    "text": gene["text"],
                    "pos_ratio_x": pos_ratio[0],
                    "pos_ratio_y": pos_ratio[1],
                    "width": rel_rect[2] if len(rel_rect) > 2 else 0,
                    "height": rel_rect[3] if len(rel_rect) > 3 else 0
                })
        
        if not local_icons:
            return [], remaining_nodes
        
        matched_nodes = []
        remaining_after_position = []
        used_in_this_round = set()
        
        for node in remaining_nodes:
            x, y, w, h = node["rect"]
            norm_x = x / win_w if win_w > 0 else 0
            norm_y = y / win_h if win_h > 0 else 0
            
            best_match = None
            best_score = 0
            
            for local in local_icons:
                if local["id"] in used_in_this_round:
                    continue
                
                # 1. 位置距离得分（归一化坐标，越小越好）
                pos_distance = ((norm_x - local["pos_ratio_x"])**2 + (norm_y - local["pos_ratio_y"])**2)**0.5
                pos_score = 1.0 - min(pos_distance, 0.3) / 0.3
                
                # 2. 尺寸匹配得分（宽高比）
                if local["width"] > 0 and local["height"] > 0:
                    width_ratio = min(w, local["width"]) / max(w, local["width"])
                    height_ratio = min(h, local["height"]) / max(h, local["height"])
                    size_score = (width_ratio + height_ratio) / 2
                else:
                    size_score = 0.5  # 没有尺寸信息时给中性分
                
                # 3. 综合得分（位置权重0.6，尺寸权重0.4）
                total_score = pos_score * 0.6 + size_score * 0.4
                
                # 🔧 阈值：位置距离必须小于0.15（归一化坐标），综合得分大于0.6
                if pos_distance < 0.15 and total_score > best_score and total_score > 0.6:
                    best_score = total_score
                    best_match = local
            
            if best_match:
                used_in_this_round.add(best_match["id"])
                matched_nodes.append({
                    "id": best_match["id"],
                    "text": best_match["text"],
                    "rect": node["rect"],
                    "type": "cv_icon",
                    "color": (0, 0, 255),
                    "match_score": best_score,
                    "match_type": "position"
                })
            else:
                remaining_after_position.append(node)
        
        return matched_nodes, remaining_after_position







    def _detect_red_badges(self, img_bgr):
        start_time = time.time()  # 👈 加这里
        
        hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)

        
        lower_red1 = np.array([0, 40, 40])
        upper_red1 = np.array([10, 255, 255])
        lower_red2 = np.array([160, 40, 40])
        upper_red2 = np.array([180, 255, 255])
        
        mask1 = cv2.inRange(hsv, lower_red1, upper_red1)
        mask2 = cv2.inRange(hsv, lower_red2, upper_red2)
        mask = cv2.bitwise_or(mask1, mask2)
        
        # 🔧 检查红色区域数量
        red_pixel_count = np.sum(mask > 0)

        
        if red_pixel_count == 0:

            return []
        
        # 形态学操作
        kernel = np.ones((3, 3), np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        
        badges = []

        for i, cnt in enumerate(contours):
            area = cv2.contourArea(cnt)
            x, y, w, h = cv2.boundingRect(cnt)
            
            if area < 20 or area > 900:
                continue
            if w > 40 or h > 40:
                continue
            
            perimeter = cv2.arcLength(cnt, True)
            if perimeter == 0:
                continue
            
            circularity = 4 * np.pi * area / (perimeter * perimeter)
            
            if circularity < 0.65:
                continue
            
            roi = img_bgr[y:y+h, x:x+w]
            number = self._ocr_badge_number(roi)
            
            if number and number.isdigit():
                num_val = int(number)
                if 1 <= num_val <= 99:
                    badges.append({
                        "rect": (x, y, w, h),
                        "number": num_val,
                        "center": (x + w//2, y + h//2)
                    })

        



        # 标记总未读徽章（不创建节点，只标记）
        for badge in badges:
            badge_x = badge["center"][0]
            badge_y = badge["center"][1]

            if badge_x < 200 and badge_y < 300:
                badge["is_total_unread"] = True


        return badges



    def _ocr_badge_number(self, roi_img):
        """对红色徽章区域进行 OCR 识别数字"""
        if roi_img.size == 0:
            return None
        
        # 尺寸过滤：小于15x15直接丢弃
        h, w = roi_img.shape[:2]
        if h < 15 or w < 15:
            return None
        
        # 第一步：HSV 提取红色区域（得到圆形轮廓）
        hsv = cv2.cvtColor(roi_img, cv2.COLOR_BGR2HSV)
        lower_red1 = np.array([0, 40, 40])
        upper_red1 = np.array([10, 255, 255])
        lower_red2 = np.array([160, 40, 40])
        upper_red2 = np.array([180, 255, 255])
        mask1 = cv2.inRange(hsv, lower_red1, upper_red1)
        mask2 = cv2.inRange(hsv, lower_red2, upper_red2)
        mask = cv2.bitwise_or(mask1, mask2)
        
        # 第二步：找到最大的轮廓（圆形背景）
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None
        
        # 取面积最大的轮廓（圆形）
        max_contour = max(contours, key=cv2.contourArea)
        x, y, cw, ch = cv2.boundingRect(max_contour)
        
        # 第三步：提取圆形内部区域（缩小一点，排除边缘）
        padding = 2
        inner_x = x + padding
        inner_y = y + padding
        inner_w = cw - padding * 2
        inner_h = ch - padding * 2
        
        if inner_w <= 0 or inner_h <= 0:
            return None
        
        # 从原始彩色图中提取内部区域
        inner_roi = roi_img[inner_y:inner_y+inner_h, inner_x:inner_x+inner_w]
        
        # 第四步：放大到 80x80
        inner_h, inner_w = inner_roi.shape[:2]
        scale = max(3, 80 // min(inner_h, inner_w))
        new_w = int(inner_w * scale)
        new_h = int(inner_h * scale)
        enlarged = cv2.resize(inner_roi, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
        
        # 第五步：转为灰度并二值化
        gray = cv2.cvtColor(enlarged, cv2.COLOR_BGR2GRAY)
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        
        # 颜色反转：黑底白字 → 白底黑字
        thresh = cv2.bitwise_not(thresh)
        
        # 第六步：形态学操作，加粗数字
        kernel = np.ones((2, 2), np.uint8)
        thickened = cv2.erode(thresh, kernel, iterations=1)
        
        # OCR 识别
        if hasattr(self, 'ocr_reader') and self.ocr_reader:
            try:
                result = self.ocr_reader.ocr(thickened, det=False, cls=False)
                if result and result[0]:
                    text = result[0][0][0].strip()
                    import re
                    numbers = re.findall(r'\d+', text)
                    if numbers:
                        return numbers[0]
            except Exception:
                pass
        
        return None






    def _get_contours(self, img_source, chat_mode=False): # 1. 统一入口名称
        """💡 物理切割：强力融合修正版"""
        import numpy as np
        import cv2
        
        # 2. 自动兼容彩色和灰度输入
        if len(img_source.shape) == 3:
            bgr_img = img_source
            gray = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2GRAY)
        else:
            gray = img_source
            bgr_img = None 
        # 3. 边缘检测
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 30, 90)
        
        # 4. 🟢 绿色通道强力补偿
        if bgr_img is not None:
            green_channel = bgr_img[:, :, 1]
            edges_g = cv2.Canny(green_channel, 20, 60) # 调低阈值，更灵敏
            edges = cv2.bitwise_or(edges, edges_g) # 合并边缘
        
        # 5🚀 恢复强力膨胀：气泡 '1' 和 '?' 需要它来维持物理形态
        kernel = np.ones((3, 5), np.uint8) 
        dilated = cv2.dilate(edges, kernel, iterations=2) 
        
        contours, _ = cv2.findContours(dilated, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        
        # 6. 获取宽高 (修复 NameError 的地方，必须使用 img_source)
        img_h, img_w = img_source.shape[:2] 
        
        valid_rects = []
        mergeable_rects = []
        
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            area = w * h
            

            
            # 💡 修复2：普通区域恢复正常门槛 (删除了 3.5 比例，时间轴完美复活)
            if 15 < area < 400000 and 5 < w < 1800 and 3 < h < 600:
                mergeable_rects.append((x, y, w, h))



        # 👇👇👇 --- 聊天模式：空间拓扑破壳协议 (不依赖颜色) --- 👇👇👇
        all_raw_candidates = list(mergeable_rects)  
        if chat_mode:
            pure_rects = []
            # 1. 区域定义：仅针对左侧搜索及联系人区域 (x < 450)
            LEFT_REGION_BOUNDARY = 450
            
            for (x1, y1, w1, h1) in mergeable_rects:
                is_bg_shell = False
                
                # 💡 [核心逻辑]：拓扑嵌套判定
                # 只要一个框在左侧区域，且宽度超过 180，且高度 > 40
                if x1 < LEFT_REGION_BOUNDARY and w1 > 180 and h1 > 40:
                    child_count = 0
                    for (x2, y2, w2, h2) in all_raw_candidates:
                        if (x1, y1, w1, h1) == (x2, y2, w2, h2): continue
                        
                        # 判定嵌套：如果 x2, y2 在 x1, y1 内部
                        if x2 >= x1 - 2 and y2 >= y1 - 2 and (x2+w2) <= (x1+w1) + 2 and (y2+h2) <= (y1+h1) + 2:
                            # 过滤掉极小的噪点，只统计有意义的子框
                            if w2 > 10 and h2 > 10:
                                child_count += 1
                    
                    # 💡 【核心杀招】：如果一个大框里包含了 2 个或更多子框，
                    # 说明它不是一个独立的按钮或消息，而是一个“背景容器”（壳）。
                    # 搜索框和第一条消息被粘在一起时，它们作为子框都在这个大壳里。
                    # 我们直接把这个大壳杀掉，只留里面的子项。
                    if child_count >= 2:
                        is_bg_shell = True

                # 只有非背景壳的内容才能进入后续合并
                if not is_bg_shell:
                    pure_rects.append((x1, y1, w1, h1))
            
            mergeable_rects = pure_rects
        # 👆👆👆 --- 过滤结束 --- 👆👆👆







        mergeable_rects.sort(key=lambda r: (r[0], r[1]))

        merged_rects = []
        for (x, y, w, h) in mergeable_rects:
            if not merged_rects:
                merged_rects.append([x, y, w, h])
                continue
            
            last = merged_rects[-1]
            lx, ly, lw, lh = last
            
            # 💡 通用合并逻辑：取消对左侧头像的绝对隔离，允许它们与相近的文本块在底层 CV 阶段就有机会合并！
            # 仅保留对底部工具栏等明显独立大图标的隔离。
            is_bottom_icon = (ly > img_h - 120 and lh < 45 and lw < 45)
            
            if is_bottom_icon:
                merge_tolerance = 5
            else:
                merge_tolerance = 15
            
            if (x <= lx + lw + merge_tolerance and y <= ly + lh + 8 and y + h >= ly - 8):
                new_x = min(lx, x)
                new_y = min(ly, y)
                new_w = max(lx + lw, x + w) - new_x
                new_h = max(ly + lh, y + h) - new_y
                merged_rects[-1] = [new_x, new_y, new_w, new_h]
            else:
                merged_rects.append([x, y, w, h])
                
        # 4. 框内嵌套去重 (🔙 完全回滚至您的 ±5px 稳定版本)
        final_rects = []
        for (x1, y1, w1, h1) in merged_rects:
            is_inside = False
            for (x2, y2, w2, h2) in merged_rects:
                if (x1, y1, w1, h1) != (x2, y2, w2, h2):
                    if x1 >= x2 - 5 and y1 >= y2 - 5 and (x1+w1) <= (x2+w2) + 5 and (y1+h1) <= (y2+h2) + 5:
                        is_inside = True
                        break
            if not is_inside:
                final_rects.append((x1, y1, w1, h1))
                

        return final_rects, all_raw_candidates





    # 🆕 在这里添加新方法
    def _is_search_related(self, text):
        """判断是否为搜索相关节点"""
        if not text:
            return False
        search_keywords = ["搜索", "搜", "查找", "查询", "寻", "找", "🔍", "search", "find"]
        return any(kw in text for kw in search_keywords)





    def _remerge_green_boxes(self, text_nodes, zone_checker=None):
        """重新合并绿框，防止吸收红框后产生重叠 (针对搜索框进行物理降噪)"""
        if not text_nodes:
            return text_nodes
        
        merged = True
        while merged:
            merged = False
            new_text_nodes = []
            
            # 排序：从上往下处理，这样我们能优先锁定最顶部的搜索框
            text_nodes.sort(key=lambda n: n["rect"][1])
            
            while text_nodes:
                node1 = text_nodes.pop(0)
                x1, y1, w1, h1 = node1["rect"]
                txt1 = node1["text"]

                merged_this = False
                for i, node2 in enumerate(text_nodes):
                    x2, y2, w2, h2 = node2["rect"]
                    txt2 = node2["text"]
                    
                    # -------------------------------------------------------
                    # 🚀 [核心修复：搜索框物理隔离协议] - 增强版
                    # -------------------------------------------------------
                    is_node1_search = self._is_search_related(txt1)
                    is_node2_search = self._is_search_related(txt2)
                    
                    # 🚫 只要有一个是搜索相关节点，直接禁止合并
                    if is_node1_search or is_node2_search:
                        continue
                    # -------------------------------------------------------


                    x_gap = max(0, max(x1, x2) - min(x1+w1, x2+w2))
                    y_gap = max(0, max(y1, y2) - min(y1+h1, y2+h2))
                    
                    # 🛡️ 物理隔离墙协议
                    if (x1 < 80 and x2 >= 80) or (x2 < 80 and x1 >= 80): continue
                    if x1 < 80 and x2 < 80 and y_gap > 8: continue
                    
                    # Zone 隔离
                    if zone_checker:
                        zid1 = zone_checker(x1 + w1//2, y1 + h1//2)
                        zid2 = zone_checker(x2 + w2//2, y2 + h2//2)
                        if zid1 != zid2 and zid1 != "Zone_Unknown" and zid2 != "Zone_Unknown":
                            continue
                    

                    
                    if x_gap <= 30 and y_gap <= 20:
                        nx, ny = min(x1, x2), min(y1, y2)
                        nw = max(x1 + w1, x2 + w2) - nx
                        nh = max(y1 + h1, y2 + h2) - ny
                        new_txt = f"{txt1} {txt2}" if y1 <= y2 else f"{txt2} {txt1}"
                        
                        text_nodes[i] = {
                            "text": new_txt,
                            "rect": (nx, ny, nw, nh),
                            "type": "ocr_text",
                            "color": (0, 255, 0)
                        }
                        merged_this = True
                        merged = True
                        break
                
                if not merged_this:
                    new_text_nodes.append(node1)
            
            text_nodes = new_text_nodes
            
        return text_nodes



    def _calculate_zones(self, original_img, all_elements_rects, chat_mode=False):
        """核心视觉算法：层次化物理切割（微信原色光学隐身版）"""
        img_h, img_w = original_img.shape[:2]


        
        # ==========================================
        # 1. 生成边缘图 & 光学隐身术
        # ==========================================
        gray = cv2.cvtColor(original_img, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 20, 80)

        # 💡 [聊天模式]：提取 HSV 色彩空间，锁定微信系绿色
        if chat_mode:
            hsv = cv2.cvtColor(original_img, cv2.COLOR_BGR2HSV)
            lower_green = np.array([35, 40, 40])
            upper_green = np.array([90, 255, 255])
            green_mask = cv2.inRange(hsv, lower_green, upper_green)

            # 稍微膨胀掩膜，包裹住抗锯齿的边缘像素
            kernel_mask = np.ones((5, 5), np.uint8)
            green_mask = cv2.dilate(green_mask, kernel_mask, iterations=1)

            # 🔪 物理破甲：在边缘图中，直接把所有绿色 UI 产生的边界线抹除！
            edges[green_mask > 0] = 0



        
        # ==========================================
        # 2. 预计算大型元素保护区域（回归严格内部保护）
        # ==========================================
        protected_zones = []
        LARGE_ELEMENT_MIN_W = 150
        LARGE_ELEMENT_MIN_H = 60 # 稍微降低门槛
        
        for (ex, ey, ew, eh) in all_elements_rects:
            if ew > LARGE_ELEMENT_MIN_W and eh > LARGE_ELEMENT_MIN_H:
                protected_zones.append({
                    'x1': ex, 'x2': ex + ew,
                    'y1': ey, 'y2': ey + eh
                })
        
        # ==========================================
        # 3. 垂直切割（恢复精准刀法）
        # ==========================================
        # 💡 将连续线条要求降低到 35%，确保能切开左侧侧边栏
        kernel_v = cv2.getStructuringElement(cv2.MORPH_RECT, (1, int(img_h * 0.4)))
        v_lines = cv2.morphologyEx(edges, cv2.MORPH_OPEN, kernel_v)
        v_proj = np.sum(v_lines > 0, axis=0)
        v_threshold = img_h * 0.4
        
        x_splits = [0]
        for x in range(img_w):
            if v_proj[x] > v_threshold:
                should_skip = False
                for pz in protected_zones:
                    # 💡 [撤销过度保护]：严格只保护元素内部 (+5 到 -5)，决不向外延展堵死缝隙
                    if pz['x1'] + 5 < x < pz['x2'] - 5:
                        should_skip = True
                        break
                if not should_skip:
                    if x - x_splits[-1] > 50:
                        x_splits.append(x)
        x_splits.append(img_w)
        
        # ==========================================
        # 4. 水平切割
        # ==========================================
        zones = []
        for i in range(len(x_splits) - 1):
            col_x1, col_x2 = x_splits[i], x_splits[i+1]
            col_w = col_x2 - col_x1
            if col_w < 50:
                continue
            
            col_edges = edges[:, col_x1:col_x2]
            
            # 💡 1. 极其宽容的连通性门槛：
            # 既然是很浅的 UI 灰线，Canny 检测后必有断点。
            # 我们只要求它有短短 25 个像素的连续片段，就承认它是一截线段，放它进入跨度库！
            kernel_len = 25 
            
            # 💡 2. 极其严格的跨度门槛：
            # 依靠你提出的完美跨度法则！要求左右两端的绝对距离达到列宽的 85%！
            # （聊天气泡再实心，跨度也不够；UI 灰线再断续，只要两端都在，跨度必达标！）
            col_h_threshold = max(col_w * 0.85, 100)
            
            y_splits = [0]
            if col_w >= 50:
                kernel_h = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_len, 1))
                h_lines = cv2.morphologyEx(col_edges, cv2.MORPH_OPEN, kernel_h)
                
                for y in range(img_h):
                    line_pixels = np.where(h_lines[y] > 0)[0]
                    if len(line_pixels) > 0:
                        leftmost = line_pixels[0]
                        rightmost = line_pixels[-1]
                        
                        # 👑 你的跨度法则核心：只看两端距离，无视中间的所有断点！
                        span_length = rightmost - leftmost 
                        
                        if span_length > col_h_threshold:
                            should_skip = False
                            for pz in protected_zones:
                                if pz['x1'] < col_x2 and pz['x2'] > col_x1:
                                    if pz['y1'] + 5 < y < pz['y2'] - 5:
                                        should_skip = True
                                        break
                                        
                            if not should_skip:
                                if y - y_splits[-1] > 25:
                                    y_splits.append(y)
            y_splits.append(img_h)
            
            # ==========================================
            # 5. 构建 zone 并验证有效性 (无缝贴合版)
            # ==========================================
            col_zones = []
            last_valid_y2 = 0
            
            for j in range(len(y_splits) - 1):
                y1, y2 = y_splits[j], y_splits[j+1]
                w, h = col_x2 - col_x1, y2 - y1
                
                # 💡 【核心修复】：把高度门槛 h < 30 改成 h < 20！
                # 这样高度只有 25px 的微信头部标题栏就能存活下来，拥有自己的 Zone 编号了！
                if w < 40 or h < 20: 
                    continue
                
                count = sum(1 for (ex, ey, ew, eh) in all_elements_rects 
                            if col_x1 <= ex + ew//2 <= col_x2 and y1 <= ey + eh//2 <= y2)
                
                is_valid_zone = False
                if count > 0:
                    is_valid_zone = True
                elif w > img_w/5 and h > img_h/5:
                    if np.sum(edges[y1:y2, col_x1:col_x2] > 0) > 500:
                        is_valid_zone = True
                
                if is_valid_zone and count == 0 and (w * h > img_w * img_h * 0.3):
                    is_valid_zone = False
                
                if is_valid_zone:
                    # 💡 强力缝合：对齐上沿，消灭真空断层
                    snapped_y1 = last_valid_y2
                    col_zones.append({
                        "rect": (col_x1, snapped_y1, w, y2 - snapped_y1), 
                        "elements_count": count
                    })
                    last_valid_y2 = y2
                    
            if col_zones:
                # 💡 强力触底：消灭底部的空白缝隙
                last_zone = col_zones[-1]
                zx, zy, zw, zh = last_zone["rect"]
                last_zone["rect"] = (zx, zy, zw, img_h - zy)
                zones.extend(col_zones)
        
        # ==========================================
        # 6. 排序和分配 ID
        # ==========================================
        zones.sort(key=lambda z: (z["rect"][0] // 100, z["rect"][1]))
        for i, z in enumerate(zones):
            z["zone_id"] = f"Zone_{i+1}"
        
        return zones


    # 🚀 [新增接口] 专门用于回马枪校验，不走 OCR，极速返回
    def capture_raw(self, window_control=None):
        """
        🚀 [感知对齐快门] 
        仅执行物理截图与格式转换。专门用于解决主脑思考盲区的“回马枪”校验。
        """
        try:
            # 💡 [关键]：优先使用传入的句柄，否则使用 scan_screen 存下的 self.window
            target_win = window_control if window_control else getattr(self, 'window', None)
            if not target_win:
                import uiautomation as auto
                target_win = auto.GetRootControl().WindowControl(Name="微信") # 兜底逻辑

            win_rect = target_win.BoundingRectangle
            
            # 💡 [关键修复 1]: 增加物理尺寸校验
            # 如果窗口被最小化或坐标异常，width/height 可能为 0 或负数，直接调用 ImageGrab 会报错
            if win_rect.width() <= 0 or win_rect.height() <= 0:
                print(f"  ⚠️ [视觉引擎] 目标窗口尺寸无效 ({win_rect.width()}x{win_rect.height()})，跳过截图")
                return None, None, None

            bbox = (win_rect.left, win_rect.top, win_rect.right, win_rect.bottom)
            
            # 物理级快门抓取
            img_rgb = ImageGrab.grab(bbox=bbox, all_screens=True)
            
            # 💡 [关键修复 2]: 确保 ImageGrab 成功拿到了对象
            if img_rgb is None:
                return None, None, None
                
            img_np = np.array(img_rgb)
            
            # 💡 [关键修复 3]: 检查 Numpy 数组是否为空
            # 这是导致你报错 "!_src.empty() in function 'cv::cvtColor'" 的直接原因
            if img_np.size == 0:
                return None, None, None

            # 确认数据非空后，再进行颜色空间转换
            raw_frame = cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)

            if raw_frame is not None:
                # 💡 重要：同步更新当前底图缓存
                self._current_raw_img = raw_frame
                # 返回三元组以匹配 brain.py 的调用: current_img, _, _
                return raw_frame, (0, 0), (0, 0)
            
            return None, None, None
        except Exception as e:
            # 增加异常详情打印，方便定位是权限问题还是坐标问题
            print(f"  ❌ [视觉崩溃] capture_raw 执行异常: {e}")
            return None, None, None




    def scan_region(self, rect, window_control=None):
        """
        🚀 L2 视觉补位：对指定区域进行局部 OCR 提取文字
        
        由 brain.py 在检测到 need_fill 空白区时调用
        
        参数：
            rect: (x, y, w, h) 屏幕绝对坐标
            window_control: 可选，保留参数用于扩展
        
        返回：
            list of dict: [{"text": "识别文字", "rect": (x,y,w,h)}, ...]
        """
        try:
            import pyautogui
            import numpy as np
            import cv2
            
            x, y, w, h = rect
            if w < 20 or h < 20:
                return []
            
            # 截图指定区域
            img_rgb = pyautogui.screenshot(region=(int(x), int(y), int(w), int(h)))
            img_bgr = cv2.cvtColor(np.array(img_rgb), cv2.COLOR_RGB2BGR)
            
            # 初始化 OCR（如果还没有）
            if not hasattr(self, 'ocr_reader'):
                from paddleocr import PaddleOCR
                import logging
                logging.getLogger("ppocr").setLevel(logging.ERROR)
                self.ocr_reader = PaddleOCR(use_angle_cls=False, lang="ch", show_log=False)
            
            # OCR 识别
            result = self.ocr_reader.ocr(img_bgr, det=True, cls=False)
            
            nodes = []
            if result and result[0]:
                for line in result[0]:
                    text = line[1][0].strip()
                    if not text or len(text) > 80:
                        continue
                    
                    # 获取文字位置（相对坐标转绝对坐标）
                    bbox = line[0]
                    x1, y1 = int(bbox[0][0]), int(bbox[0][1])
                    x2, y2 = int(bbox[2][0]), int(bbox[2][1])
                    node_w, node_h = x2 - x1, y2 - y1
                    
                    nodes.append({
                        "text": text,
                        "rect": (x + x1, y + y1, node_w, node_h)
                    })
            
            print(f"  🔍 [L2补位] 区域({w}x{h}) OCR识别到 {len(nodes)} 个文字块")
            return nodes
            
        except Exception as e:
            print(f"  ⚠️ [L2补位失败] {e}")
            return []





    def scan_screen(self, window_control, app_name="通用应用", target_zone_id=None, chat_mode=False):
        if isinstance(window_control, (tuple, list)) and len(window_control) == 4:
            return self.scan_region(window_control, app_name)


        """
        [降级路径] 纯粹的 CV+OCR 视觉引擎
        由大脑直接调度，仅在 API 引擎失效时唤醒。执行物理截图与 PaddleOCR 强力穿透。
        """
        if not window_control:
            return None

        # 💡 [职能聚焦] 视觉引擎只负责物理扫描。保存句柄用于 capture_raw 回马枪。
        self.window = window_control 
        print("\n👁️ [视觉中枢] 激活黑盒物理穿透协议 (CV + OCR)...")
        
        t_start = time.time()
        
        # ✅ 增加窗口有效性检查
        try:
            win_rect = window_control.BoundingRectangle
            if win_rect.width() <= 0 or win_rect.height() <= 0:
                print(f"  ⚠️ [视觉引擎] 窗口尺寸无效，跳过扫描")
                return None
        except Exception as e:
            print(f"  ⚠️ [视觉引擎] 窗口句柄失效: {e}")
            return None
        
        win_w, win_h = win_rect.right - win_rect.left, win_rect.bottom - win_rect.top
        
        # 🟢 物理级快门抓取 (这是视觉引擎产生功耗的开始)
        try:
            bbox = (win_rect.left, win_rect.top, win_rect.right, win_rect.bottom)
            img_rgb = ImageGrab.grab(bbox=bbox, all_screens=True)
            
            # ✅ 检查截图是否成功
            if img_rgb is None:
                print(f"  ⚠️ [视觉引擎] 截图失败，图像为空")
                return None
            
            img_np = np.array(img_rgb)
            if img_np.size == 0:
                print(f"  ⚠️ [视觉引擎] 截图数组为空")
                return None
            
            img_bgr = cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)
            print(f"  ⏱️ [截图完成] 耗时 {time.time() - t_start:.2f} 秒")  


        except Exception as e:
            print(f"  ⚠️ [视觉引擎] 截图异常: {e}")
            return None
        
        # 💡 [修复点 1]：在这里保存底图快照，这是“回马枪”比对的基准！
        self._current_raw_img = img_bgr.copy() 

        img_gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        img_h, img_w = img_gray.shape

        # 1. 基因图库已知图标 - 已改用哈希匹配，不再使用模板匹配
        gene_nodes = []  # 留空，后续用哈希匹配代替
        
        # 2. CV 定位候选区域 (包含 raw_candidates 供后续“孙框探测”打标)
        print("  🚀 [优化扫描] CV 快速定位所有候选区域...")
        all_candidates, raw_candidates = self._get_contours(img_gray, chat_mode)
        print(f"  ⏱️ [CV定位完成] 耗时 {time.time() - t_start:.2f} 秒")  



        # ... (后续接 PaddleOCR 和 Zone 划分逻辑) ...

        

        # 2. 初始化 PaddleOCR 引擎
        if not hasattr(self, 'ocr_reader'):
            from paddleocr import PaddleOCR
            import logging
            logging.getLogger("ppocr").setLevel(logging.ERROR)
            print("     🔧 初始化飞桨引擎... [🚀 动力模式: 智能张量过滤]")
            self.ocr_reader = PaddleOCR(use_angle_cls=False, lang="ch", show_log=False)

        print("     🧠 [全局并发] 正在将所有独立碎片打包至底层并发通道...")
        global_id_counter = 1
        all_elements_rects = []
        final_nodes = []
        unknown_rects_for_vlm = []





        # ==========================================================
        # 基因图标优先装箱（保持不变）
        # ==========================================================
        # A. 基因图标优先装箱
        known_icon_rects = []
        raw_nodes = []
        for gn in gene_nodes:
            gx, gy, gw, gh = gn["rect"]
            all_elements_rects.append((gx, gy, gw, gh))
            known_icon_rects.append((gx, gy, gw, gh))
            raw_nodes.append({
                "text": gn["text"], "rect": (gx, gy, gw, gh),
                "type": "cv_icon", "color": (0, 0, 255)
            })
        
        # ==========================================================
        # CV 候选区域处理（只做切割，不做 OCR）
        # ==========================================================
        unknown_cv_boxes = []
        original_idx_map = {}  # 记录新索引到原始索引的映射
        for i, (cx, cy, cw, ch) in enumerate(all_candidates):
            if cw < 8 or ch < 8:
                continue
            
            is_known = False
            for (gx, gy, gw, gh) in known_icon_rects:
                if abs((cy+ch//2) - (gy+gh//2)) < 15 and abs((cx+cw//2) - (gx+gw//2)) < 15:
                    is_known = True
                    break
            if is_known:
                continue
            
            new_idx = len(unknown_cv_boxes)
            unknown_cv_boxes.append((cx, cy, cw, ch))
            original_idx_map[new_idx] = i  # 记录映射关系
        




        # ==========================================================
        # 🆕 XY 射线检测：从中心轴线发射“红线”贯穿判定
        # ==========================================================
        # 1. 收集所有候选小框
        small_boxes = []
        for i, (cx, cy, cw, ch) in enumerate(all_candidates): 
            if (4 < cw < 70) and (4 < ch < 70):
                small_boxes.append({
                    "idx": i,
                    "x": cx, "y": cy, "w": cw, "h": ch,
                    "center_x": cx + cw // 2,
                    "center_y": cy + ch // 2
                })
        
        array_area_indices = set()
        
        for box in small_boxes:
            # 2. 水平射线：统计有多少邻居被我的“中心红线”贯穿
            horizontal_count = 0
            for other in small_boxes:
                if other["idx"] == box["idx"]: continue
                
                # 💡 核心逻辑：如果对方的中心高度(center_y)在我的高度范围内，
                # 或者我的中心高度在对方的高度范围内，就算“一根红线串起来”
                # 这里为了更鲁棒，直接判断中心点垂直距离是否小于 12 像素（约半个图标高）
                if abs(box["center_y"] - other["center_y"]) < 12:
                    horizontal_count += 1
            
            # 3. 垂直射线：同理判定垂直阵列
            vertical_count = 0
            for other in small_boxes:
                if other["idx"] == box["idx"]: continue
                
                # 只要两个框的中心 X 坐标接近，视为同一列
                if abs(box["center_x"] - other["center_x"]) < 12:
                    vertical_count += 1
            
            # 4. 判定：只要水平有 2 个邻居（共 3 个）或垂直有 4 个，标记为阵列
            if horizontal_count >= 2 or vertical_count >= 4:
                array_area_indices.add(box["idx"])



        
        # ==========================================================
        # 🆕 智能分块 OCR：保护跨越切割线的完整框
        # ==========================================================
        print("     🔍 [智能分块OCR] 正在识别整个画面...")
        full_ocr_start = time.time()
        
        SUGGESTED_SIZE = 1200
        MAX_SINGLE_CUT_SIZE = 2000 # 🚀 关键修复：定义 2000px 阈值
        split_lines = []
        crossing_boxes_list = []
        
        if win_w <= SUGGESTED_SIZE and win_h <= SUGGESTED_SIZE:
            # 小窗口：直接全图 OCR
            print("      📐 [OCR模式] 小窗口，直接全图识别")
            full_ocr_result = self.ocr_reader.ocr(img_bgr, det=True, cls=False)
            ocr_boxes_list = []
            if full_ocr_result and full_ocr_result[0]:
                for line in full_ocr_result[0]:
                    box = line[0]
                    text = line[1][0].strip()
                    if not text: continue
                    xs = [p[0] for p in box]
                    ys = [p[1] for p in box]
                    center_x = int(sum(xs) / 4)
                    center_y = int(sum(ys) / 4)
                    ocr_boxes_list.append({
                        "center": (center_x, center_y),
                        "text": text,
                        "box": box,
                        "rect": (int(min(xs)), int(min(ys)), int(max(xs)-min(xs)), int(max(ys)-min(ys)))
                    })



        else:
            # 📐 [自适应分块 - 逻辑行保护版] 优先横切以保护文字完整性
            print(f"      📐 [OCR模式] 窗口({win_w}x{win_h})，执行“优先横切”策略...")
            mid_x, mid_y = win_w // 2, win_h // 2
            split_lines = []
            blocks = []

            # 💡 级别 A：超大应用窗口 (宽高均 > 2000) -> 切十字
            if win_w > MAX_SINGLE_CUT_SIZE and win_h > MAX_SINGLE_CUT_SIZE:
                print("      📏 [分级: 极限] 双向超限，执行十字分割")
                split_lines = [{"direction": "vertical", "pos": mid_x}, {"direction": "horizontal", "pos": mid_y}]
                blocks = [
                    {"name": "左上", "x1": 0, "y1": 0, "x2": mid_x, "y2": mid_y},
                    {"name": "右上", "x1": mid_x, "y1": 0, "x2": win_w, "y2": mid_y},
                    {"name": "左下", "x1": 0, "y1": mid_y, "x2": mid_x, "y2": win_h},
                    {"name": "右下", "x1": mid_x, "y1": mid_y, "x2": win_w, "y2": win_h},
                ]
            
            # 💡 级别 B：1200-2000px 之间，无论宽窄，坚决优先水平横切！
            else:
                print(f"      📏 [分级: 适配] 采用“逻辑行保护法”，执行水平单刀分割")
                split_lines = [{"direction": "horizontal", "pos": mid_y}]
                blocks = [
                    {"name": "上半", "x1": 0, "y1": 0, "x2": win_w, "y2": mid_y},
                    {"name": "下半", "x1": 0, "y1": mid_y, "x2": win_w, "y2": win_h},
                ]




            # 1. 找出跨越切割线的 CV 框（基于原始 all_candidates）
            crossing_boxes = []
            for i, (cx, cy, cw, ch) in enumerate(all_candidates):
                crossing = False
                for line in split_lines:
                    if line["direction"] == "vertical" and cx < line["pos"] < cx + cw:
                        crossing = True
                    if line["direction"] == "horizontal" and cy < line["pos"] < cy + ch:
                        crossing = True
                if crossing:
                    ex_cx, ex_cy = max(0, cx - 5), max(0, cy - 5)
                    ex_cw, ex_ch = min(img_w - ex_cx, cw + 10), min(img_h - ex_cy, ch + 10)
                    crossing_boxes.append({"rect": (ex_cx, ex_cy, ex_cw, ex_ch), "original_idx": i})
            


            # 2. ⚡ 智能分流识别：平衡 B21 精度与全局速度
            crossing_ocr_results = []
            if crossing_boxes:
                deep_tasks = []   # 复杂多行块 (B21类)
                fast_patches = [] # 简单单行块 (全量投递)
                fast_infos = []

                for box_info in crossing_boxes:
                    bx, by, bw, bh = box_info["rect"]
                    aspect_ratio = bw / float(bh) if bh > 0 else 0
                    # 💡 判断：高且方走深度模式，矮或长走极速模式
                    if (bh > 45 and aspect_ratio < 6.0) or (bw * bh > 8000 and aspect_ratio < 1.5):
                        deep_tasks.append(box_info)
                    else:
                        crop_img = img_bgr[by:by+bh, bx:bx+bw]
                        if crop_img.size > 0:
                            fast_patches.append(crop_img)
                            fast_infos.append((bx, by))

                # 深度路径：处理 B21 等多行复杂块
                for task in deep_tasks:
                    tx, ty, tw, th = task["rect"]
                    try:
                        res = self.ocr_reader.ocr(img_bgr[ty:ty+th, tx:tx+tw], det=True, cls=False)
                        if res and res[0]:
                            for line in res[0]:
                                b, (t, c) = line[0], line[1]
                                if not t.strip(): continue
                                xs, ys = [p[0] + tx for p in b], [p[1] + ty for p in b]
                                crossing_ocr_results.append({
                                    "center": (int(sum(xs)/4), int(sum(ys)/4)),
                                    "text": t.strip(),
                                    "rect": (int(min(xs)), int(min(ys)), int(max(xs)-min(xs)), int(max(ys)-min(ys)))
                                })
                    except: pass

                # 极速路径：全量一次性投递所有单行碎片
                if fast_patches:
                    try:
                        batch_res, _ = self.ocr_reader.text_recognizer(fast_patches)
                        for idx, res in enumerate(batch_res):
                            txt = res[0] if isinstance(res, (list, tuple)) else res
                            if txt and str(txt).strip():
                                fx, fy = fast_infos[idx]
                                f_h, f_w = fast_patches[idx].shape[:2]
                                crossing_ocr_results.append({
                                    "center": (fx + f_w//2, fy + f_h//2),
                                    "text": str(txt).strip(),
                                    "rect": (fx, fy, f_w, f_h)
                                })
                    except: pass


            
            # 3. 创建蒙版，标记需要排除的区域
            mask = np.zeros((win_h, win_w), dtype=np.uint8)
            for box_info in crossing_boxes:
                x, y, w, h = box_info["rect"]
                mask[y:y+h, x:x+w] = 255
            
            # 4. 对正常区块进行 OCR
            normal_ocr_results = []
            for block in blocks:
                x1, y1, x2, y2 = block["x1"], block["y1"], block["x2"], block["y2"]
                block_w = x2 - x1
                block_h = y2 - y1
                if block_w <= 0 or block_h <= 0:
                    continue
                block_img = img_bgr[y1:y2, x1:x2]
                block_mask = mask[y1:y2, x1:x2]
                block_img_masked = block_img.copy()
                block_img_masked[block_mask == 255] = [255, 255, 255]
                try:
                    result = self.ocr_reader.ocr(block_img_masked, det=True, cls=False)
                    if result and result[0]:
                        for line in result[0]:
                            box = line[0]
                            text = line[1][0].strip()
                            if not text:
                                continue
                            xs = [p[0] + x1 for p in box]
                            ys = [p[1] + y1 for p in box]
                            center_x = int(sum(xs) / 4)
                            center_y = int(sum(ys) / 4)
                            normal_ocr_results.append({
                                "center": (center_x, center_y),
                                "text": text,
                                "box": [[xs[0], ys[0]], [xs[1], ys[1]], [xs[2], ys[2]], [xs[3], ys[3]]],
                                "rect": (int(min(xs)), int(min(ys)), int(max(xs)-min(xs)), int(max(ys)-min(ys)))
                            })
                except Exception as e:
                    print(f"        ⚠️ {block['name']} 识别失败: {e}")
            

            
            # 5. 合并结果
            ocr_boxes_list = crossing_ocr_results + normal_ocr_results

        
        full_ocr_time = time.time() - full_ocr_start
        print(f"  ⏱️ [OCR完成] 总耗时 {time.time() - t_start:.2f} 秒")  


        # ==========================================================
        # 🆕 OCR 文字块与 CV 框的智能分配（每个文字块只分配一次）
        # ==========================================================
        # 🔧 第1步：初始化 box_text_map
        box_text_map = {i: [] for i in range(len(unknown_cv_boxes))}
        
        # 🔧 第2步：记录已分配的 OCR 索引
        used_ocr_indices = set()
        ocr_assigned = set()
        
        # 🔧 第3步：遍历分配
        for idx, ocr_item in enumerate(ocr_boxes_list):
            if idx in ocr_assigned:
                continue
                
            ocr_text = ocr_item["text"]
            ocr_rect = ocr_item["rect"]
            ocr_x, ocr_y, ocr_w, ocr_h = ocr_rect
            
            # 找出所有与这个 OCR 文字块重叠的 CV 框
            overlapped = []
            for i, (cx, cy, cw, ch) in enumerate(unknown_cv_boxes):
                if (cx < ocr_x + ocr_w and cx + cw > ocr_x and
                    cy < ocr_y + ocr_h and cy + ch > ocr_y):
                    overlapped.append(i)
            
            if len(overlapped) == 1:
                # 只有一个框重叠，正常分配
                if ocr_text not in box_text_map[overlapped[0]]:
                    box_text_map[overlapped[0]].append(ocr_text)
                ocr_assigned.add(idx)
                
            elif len(overlapped) > 1:
                # 多个框重叠，需要拆分文字
                total_width = sum(unknown_cv_boxes[i][2] for i in overlapped)
                char_pos = 0
                total_chars = len(ocr_text)
                
                for box_idx, i in enumerate(overlapped):
                    box_width = unknown_cv_boxes[i][2]
                    char_count = max(1, int(total_chars * box_width / total_width))
                    if box_idx == len(overlapped) - 1:
                        char_count = total_chars - char_pos
                    
                    if char_pos < total_chars:
                        sub_text = ocr_text[char_pos:char_pos + char_count].strip()
                        if sub_text:
                            box_text_map[i].append(sub_text)
                        char_pos += char_count
                ocr_assigned.add(idx)


        
        # ==========================================================
        # 🆕 语义降级与清洗：精准过滤阵列区噪点 & 全局大框单字符噪点
        # ==========================================================
        for i, (cx, cy, cw, ch) in enumerate(unknown_cv_boxes):
            texts = box_text_map[i]
            if not texts:
                continue
            
            # 获取当前框是否在阵列区
            original_idx = original_idx_map.get(i, i)
            is_in_array = original_idx in array_area_indices
            
            # 将框内所有 OCR 文本合并并去除首尾空格
            combined_text = "".join(texts).strip()
            text_len = len(combined_text)

            if is_in_array:
                # 💡 规则 1：阵列区内，只杀“单字符”噪点（<=1），坚决保护 >= 2 的真实文字！
                # 这样可以防止“发送”等按钮被误杀，同时清除图标误识别的单字母
                if text_len <= 1:
                    if combined_text not in ["Q", "q", "α"]:
                        box_text_map[i] = [] # 剥夺文字，使其回归 B 类图标身份
            else:
                # 💡 规则 2：非阵列区 + 宽度大于 70 像素 + 仅有 1 个字符 = 全局大框单字噪点！
                # 专门针对大头像或背景纹理被误认为字母的情况
                if cw > 70 and text_len <= 1:
                    print(f"  🧹 [全局清洗] 拦截到非阵列区巨型单字噪点: '{combined_text}' (宽:{cw})")
                    box_text_map[i] = [] 

        # --- 收集孤儿文字：中心点没落在任何 CV 框里的 OCR 结果 ---
        orphan_ocr_texts = []
        for ocr_item in ocr_boxes_list:
            matched = False
            for i, (cx, cy, cw, ch) in enumerate(unknown_cv_boxes):
                ocr_cx, ocr_cy = ocr_item["center"]
                if cx <= ocr_cx <= cx + cw and cy <= ocr_cy <= cy + ch:
                    matched = True
                    break
            if not matched:
                orphan_ocr_texts.append(ocr_item)

        # ==========================================================
        # 🆕 硬分配：将未匹配的文字强制分配给坐标重叠的框 (核心：解决红框/断裂问题)
        # ==========================================================
        # 这一段绝对不能丢！它负责把由于坐标偏移没装进框里的文字“捞回来”
        for ocr_item in orphan_ocr_texts[:]:
            ocr_text = ocr_item["text"]
            if len(ocr_text) < 2: # 此时可以安全跳过单字符，让它们去最后的拦截区
                continue
            
            ocr_rect = ocr_item["rect"]
            ocr_x, ocr_y, ocr_w, ocr_h = ocr_rect
            
            best_match = None
            best_overlap = 0
            
            for i, (cx, cy, cw, ch) in enumerate(unknown_cv_boxes):
                overlap_x = max(0, min(cx + cw, ocr_x + ocr_w) - max(cx, ocr_x))
                overlap_y = max(0, min(cy + ch, ocr_y + ocr_h) - max(cy, ocr_y))
                overlap_area = overlap_x * overlap_y
                
                if overlap_area > 0:
                    if overlap_area > best_overlap:
                        best_overlap = overlap_area
                        best_match = i
            
            if best_match is not None:
                if ocr_text not in box_text_map[best_match]:
                    box_text_map[best_match].append(ocr_text)
                    orphan_ocr_texts.remove(ocr_item)

        # ==========================================================
        # 🚀 [修正版] 孤儿节点自立门户前的“最后审判”
        # ==========================================================
        for ocr_item in orphan_ocr_texts:
            ocr_text = ocr_item["text"]
            ocr_rect = ocr_item["rect"] # (x, y, w, h)
            ocr_y = ocr_rect[1] 

            # 1. [物理消灭]：拦截底部的单字符噪声
            if len(ocr_text) < 2 and ocr_y > img_h - 150:
                print(f"  🚫 [最后防线] 已拦截并丢弃底部噪点: {ocr_text}")
                continue 

            # 2. [核心修复点]：获取当前 unknown_cv_boxes 的长度作为新框的唯一索引
            new_idx = len(unknown_cv_boxes) 
            
            # 3. 先入库 CV 框
            unknown_cv_boxes.append(ocr_rect)
            
            # 4. 同步为这个新索引建立文字映射，确保 i 与 map[i] 绝对对齐
            box_text_map[new_idx] = [ocr_text] 
            








        # 🧱 [神级架构升级] 在任何合并动作之前，提前执行 Zone 物理切割！
        # 此时的 unknown_cv_boxes 是最原始、最纯净的碎方块，绝对没有跨界合并的巨型方块干扰切割线！



        # ==========================================================
        # 🆕 红色未读数字徽章检测（聊天模式专用）
        # ==========================================================


        red_badges = []
        if chat_mode:
            red_badges = self._detect_red_badges(img_bgr)





        zones = self._calculate_zones(img_bgr, unknown_cv_boxes, chat_mode)
        print(f"  ⏱️ [Zone切割完成] 耗时 {time.time() - t_start:.2f} 秒")  

        def get_zone_id(cx, cy):
            for z in zones:
                zx, zy, zw, zh = z["rect"]
                if zx <= cx <= zx+zw and zy <= cy <= zy+zh:
                    return z.get("zone_id", "Zone_Unknown")
            return "Zone_Unknown"




        # ==========================================================
        # E. 🌟 语义分离：先给碎片的阵营定性 (绿框 vs 红框)
        # ==========================================================
        text_nodes = []
        non_text_nodes = []

        # 🔧 收集匹配成功的B类节点位置（用于保护）
        matched_b_rects = set()
        if 'matched_b_nodes' in locals():
            for matched in matched_b_nodes:
                matched_b_rects.add(matched["rect"])

        for i, (cx, cy, cw, ch) in enumerate(unknown_cv_boxes):
            # 获取它是否属于阵列区的身份
            original_idx = original_idx_map.get(i, i)
            
            # 💡 核心修复 1：仅对底部 150px 范围内的阵列成员发放“金钟罩”
            # 这样左侧列表的头像（虽符合阵列尺寸）不会被保护，从而能被名字正常吸收
            is_array = (original_idx in array_area_indices) and (cy > img_h - 150)

            # 🔧 检查这个框是否已经是匹配成功的B类节点
            is_matched_b = False
            for mr in matched_b_rects:
                if abs(cx - mr[0]) < 10 and abs(cy - mr[1]) < 10:
                    is_matched_b = True
                    break
            
            if is_matched_b:
                # 已经是匹配成功的B类节点，直接加入 non_text_nodes，不被OCR覆盖
                non_text_nodes.append({
                    "text": "[未知交互区]",  # 稍后会被替换成正确的名称
                    "rect": (cx, cy, cw, ch),
                    "type": "cv_icon",
                    "color": (0, 0, 255),
                    "is_array_icon": is_array,
                    "matched": True
                })
                continue

            texts = box_text_map.get(i, [])
            if texts:
                merged_txt = " ".join(texts)


                text_nodes.append({
                    "text": merged_txt, 
                    "rect": (cx, cy, cw, ch),
                    "type": "ocr_text", 
                    "color": (0, 255, 0)
                })
            else:
                non_text_nodes.append({
                    "text": "[未知交互区]", 
                    "rect": (cx, cy, cw, ch),
                    "type": "cv_unknown", 
                    "color": (0, 0, 255),
                    "is_array_icon": is_array  # 👈 只有底栏图标会持有 True
                })



            # 🆕 过滤掉右上角区域的节点（直接变成 B 类，不参与合并）
            filtered_text_nodes = []
            for node in text_nodes:
                nx, ny, nw, nh = node["rect"]
                if ny < 100 and nx > win_w - 240:
                    # 右上角节点直接转为 non_text_nodes（B 类）
                    non_text_nodes.append({
                        "text": node["text"],
                        "rect": (nx, ny, nw, nh),
                        "type": "cv_unknown",
                        "color": (0, 0, 255)
                    })
                else:
                    filtered_text_nodes.append(node)
            text_nodes = filtered_text_nodes













        # F. 🌟 指挥官绝杀：绿框专属引力场
        if chat_mode:
            changed = True
            while changed:
                changed = False
                merged_text_nodes = []
                while text_nodes:
                    node1 = text_nodes.pop(0)
                    x1, y1, w1, h1 = node1["rect"]
                    txt1 = node1["text"]
                    
                    merged = False
                    for i, node2 in enumerate(text_nodes):
                        x2, y2, w2, h2 = node2["rect"]
                        txt2 = node2["text"]
                        
                        x_gap = max(0, max(x1, x2) - min(x1+w1, x2+w2))
                        y_gap = max(0, max(y1, y2) - min(y1+h1, y2+h2))
                        
                        # 物理隔离墙判定
                        if (x1 < 80 and x2 >= 80) or (x2 < 80 and x1 >= 80): continue
                            
                        # Zone 隔离判定
                        zid1 = get_zone_id(x1 + w1//2, y1 + h1//2)
                        zid2 = get_zone_id(x2 + w2//2, y2 + h2//2)
                        if zid1 != zid2 and zid1 != "Zone_Unknown" and zid2 != "Zone_Unknown":
                            continue
                        
                        # 💡 核心修复 2：收紧纵向合并阈值 (y_gap 从 14 降到 8)
                        # 确保微信紧凑列表中，上下两个不同的联系人条目不会被强行粘连
                        y_overlap = max(0, min(y1 + h1, y2 + h2) - max(y1, y2))
                        is_same_row = (y_overlap > min(h1, h2) * 0.5) and (x_gap <= 30)
                        is_same_para = (abs(x1 - x2) < 15 or abs((x1+w1/2) - (x2+w2/2)) < 15) and (y_gap <= 8)
                        
                        if is_same_row or is_same_para:
                            nx, ny = min(x1, x2), min(y1, y2)
                            nw, nh = max(x1+w1, x2+w2) - nx, max(y1+h1, y2+h2) - ny
                            new_txt = f"{txt1} {txt2}" if y1 <= y2 else f"{txt2} {txt1}"
                            text_nodes[i] = {"text": new_txt, "rect": (nx, ny, nw, nh), "type": "ocr_text", "color": (0, 255, 0)}
                            merged, changed = True, True
                            break
                            
                    if not merged:
                        merged_text_nodes.append(node1)
                text_nodes = merged_text_nodes



            # 🛡️ F.5 🌟 寄生红框肃清与吸收协议
            surviving_non_text_nodes = []
            changed = True
            
            for _ in range(3):
                if not changed:
                    break
                changed = False
                surviving_non_text_nodes = []
                
                for red_node in non_text_nodes:
                    # 💡 [核心修复 1]：阵列金钟罩保护。
                    # 配合 E 段的区域限制，此处仅保护 Zone_7（底部工具栏）且被判定为阵列的图标。
                    if red_node.get("is_array_icon", False):
                        surviving_non_text_nodes.append(red_node)
                        continue 

                    rx, ry, rw, rh = red_node["rect"]
                    rcx, rcy = rx + rw // 2, ry + rh // 2
                    is_parasite = False
                    
                    # 获取红框所在的 Zone
                    rzid = get_zone_id(rcx, rcy)
                    
                    for green_node in text_nodes:
                        gx, gy, gw, gh = green_node["rect"]
                        
                        # 物理隔离墙判定
                        if (rx < 80 and gx >= 80) or (gx < 80 and rx >= 80):
                            continue
                            
                        # 💡 【核心防线】禁止跨 Zone 去吸收红框！
                        gzid = get_zone_id(gx + gw//2, gy + gh//2)
                        if rzid != gzid and rzid != "Zone_Unknown" and gzid != "Zone_Unknown":
                            continue
                            
                        # 🛡️ 智能隔离墙：区分“UI图标”(头像/按钮) 和 “表单标签”(姓名:)
                        is_typical_icon = (rw <= 45 and rh <= 45) and (0.6 <= rw / rh <= 1.6)
                        
                        y_ov = min(gy+gh, ry+rh) - max(gy, ry)
                        
                        if is_typical_icon:
                            # 判定 A: 几何包含
                            is_inside = (gx <= rcx <= gx + gw and gy <= rcy <= gy + gh)
                            overlap_w = max(0, min(gx+gw, rx+rw) - max(gx, rx))
                            overlap_h = max(0, min(gy+gh, ry+rh) - max(gy, ry))
                            
                            # 💡 核心修复 2：放宽对左侧相邻红框（头像类）的吸收条件到 80px！
                            # 确保名字绿框能稳稳“够到”并吃掉左侧被剥离出来的头像。
                            is_left_adjacent = (-20 <= gx - (rx + rw) <= 80) and (y_ov > min(gh, rh) * 0.3)
                            
                            # 💡 允许吃掉右侧的静音、未读等小挂件图标
                            is_trailing_icon = (-20 <= rx - (gx + gw) <= 60) and (y_ov > min(gh, rh) * 0.3)
                            
                            if is_inside or (overlap_w * overlap_h >= rw * rh * 0.4) or is_left_adjacent or is_trailing_icon:
                                is_parasite = True
                        
                        # 判定 3：垂直相邻且水平重叠（针对非典型图标或边缘碎片）
                        if not is_parasite:
                            y_overlap = min(gy + gh, ry + rh) - max(gy, ry)
                            if y_overlap > min(gh, rh) * 0.3:
                                x_gap = max(0, max(rx, gx) - min(rx + rw, gx + gw))
                                # 💡 同步放大此处的 X 轴吸力到 80px，强化合并效果
                                if x_gap <= 80:
                                    is_parasite = True
                        
                        if is_parasite:
                            new_gx = min(gx, rx)
                            new_gy = min(gy, ry)
                            new_gw = max(gx + gw, rx + rw) - new_gx
                            new_gh = max(gy + gh, ry + rh) - new_gy
                            
                            # 如果尺寸发生变化，更新绿框并标记 state 为已改变
                            if new_gx != gx or new_gy != gy or new_gw != gw or new_gh != gh:
                                green_node["rect"] = (new_gx, new_gy, new_gw, new_gh)
                                changed = True
                            break
                    
                    if not is_parasite:
                        surviving_non_text_nodes.append(red_node)
                
                non_text_nodes = surviving_non_text_nodes



                
                if changed:
                    # 传入 zone_checker 进行合法校验
                    text_nodes = self._remerge_green_boxes(text_nodes, zone_checker=get_zone_id)





        # ==========================================================
        # 🆕 图像哈希匹配：为新B类节点匹配本地基因ID
        # ==========================================================
        # 收集所有新B类节点的图像
        new_b_nodes_for_match = []
        for node in non_text_nodes:
            if node.get("text") == "[未知交互区]":
                # 裁剪图像
                cx, cy, cw, ch = node["rect"]
                crop_img = img_bgr[cy:cy+ch, cx:cx+cw]
                if crop_img.size > 0:
                    new_b_nodes_for_match.append({
                        "rect": node["rect"],
                        "img": crop_img,
                        "original_node": node
                    })
        

        # 进行哈希匹配
        matched_b_nodes, remaining_new_b_nodes = self._match_icons_by_hash(new_b_nodes_for_match, app_name, win_w, win_h)
        
        # 更新匹配成功的节点
        matched_rects = set()
        for matched in matched_b_nodes:
            rect_tuple = matched["rect"]
            matched_rects.add(rect_tuple)
            # 替换原节点
            for i, node in enumerate(non_text_nodes):
                if node["rect"] == matched["rect"]:
                    non_text_nodes[i] = {
                        "text": matched["text"],
                        "rect": matched["rect"],
                        "type": "cv_icon",
                        "color": (0, 0, 255),
                        "matched": True
                    }
                    break
        
        # 🔧 修复：确保未匹配的节点保持为B类，不会被OCR文字覆盖
        for i, node in enumerate(non_text_nodes):
            if node.get("rect") not in matched_rects:
                # 确保未匹配节点是B类格式
                non_text_nodes[i]["text"] = "[未知交互区]"
                non_text_nodes[i]["type"] = "cv_unknown"
                non_text_nodes[i]["color"] = (0, 0, 255)
        

        










        # G. 🌟 预封装资产 (暂不分配 ID，存入 raw_nodes 等待 Zone 切割后排序)
        # 如果你前面的 A 段没有定义 raw_nodes，就在这里初始化一下：
        if 'raw_nodes' not in locals():
            raw_nodes = []
            
        for node in non_text_nodes + text_nodes:
            # 给组合完毕的绿框文本套上中括号装甲
            if node["type"] == "ocr_text":
                node["text"] = f"[{node['text']}]"
                
            all_elements_rects.append(node["rect"])
            raw_nodes.append(node) # 放入待排序池
            
            if node["type"] == "cv_unknown":
                unknown_rects_for_vlm.append(node["rect"])
        # ==========================================
        # 🔵 区域数据封装 (直接使用开局算好的绝对领域 zones)
        # ==========================================

        
        zone_semantics = {}
        zone_map_path = os.path.join(self.ui_lib_dir, app_name, "zone_map.json")
        if os.path.exists(zone_map_path):
            try:
                with open(zone_map_path, "r", encoding="utf-8") as f:
                    zone_semantics = json.load(f)
            except:
                pass
        # 💡 【修复2：按 Zone 顺序 + 物理坐标布局，重新分配专属 ID】
        a_counter = 1  # 绿框 (文字) 计数器
        b_counter = 1  # 红/蓝框 (UI/图标) 计数器
        final_nodes = []
        assigned_node_indices = set()
        
        summary_dict = {}
        flat_nodes = []
        
        for z in zones:
            zx, zy, zw, zh = z["rect"]
            zid = z["zone_id"]
            

            
            # 1. 收集当前 Zone 的节点
            zone_nodes = []
            for i, node in enumerate(raw_nodes):
                if i in assigned_node_indices: continue
                nx, ny, nw, nh = node["rect"]
                ncx, ncy = nx + nw//2, ny + nh//2
                if zx <= ncx <= zx+zw and zy <= ncy <= zy+zh:
                    zone_nodes.append((i, node))
            
            # 2. 排序
            zone_nodes.sort(key=lambda item: (item[1]["rect"][1] // 20, item[1]["rect"][0]))
            
            # 💡 [关键修正] 初始化清单，防止 NameError
            elements_in_zone = []
            
            # 3. 派发专属 ID 并执行【逻辑行穿透算法 & 视觉可视化探针】
            # --- [步骤 A: 预扫描嵌套特征] ---
            nested_indices = []
            for idx, node in zone_nodes:
                nx, ny, nw, nh = node["rect"]
                children = [r for r in raw_candidates if r[0] > nx+2 and r[1] > ny+2 and (r[0]+r[2]) < (nx+nw-2) and (r[1]+r[3]) < (ny+nh-2)]
                is_nested = False
                for c_rect in children:
                    cx_c, cy_c, cw_c, ch_c = c_rect
                    if any(gx > cx_c+1 and gy > cy_c+1 and (gx+gw) < (cx_c+cw_c-1) and (gy+gh) < (cy_c+ch_c-1) for (gx, gy, gw, gh) in raw_candidates):
                        is_nested = True
                        break
                if is_nested:
                    nested_indices.append(idx)













            # 3. 派发专属 ID 并执行【纵向双线穿透 & 复杂度熔断算法】
            # --- [核心修复：先建立全局索引表] ---
            # 必须在所有逻辑开始前定义，防止 NameError
            node_lookup = {idx: node for idx, node in zone_nodes}
            
            # --- [步骤 A: 预扫描消息种子 (锚点)] ---
            nested_indices = []
            for idx, node in zone_nodes:
                nx, ny, nw, nh = node["rect"]
                # 寻找孙框 (爷爷->爸爸->孙子)
                children = [r for r in raw_candidates if r[0] > nx and r[1] > ny and (r[0]+r[2]) < (nx+nw) and (r[1]+r[3]) < (ny+nh)]
                is_nested = False
                for c_rect in children:
                    cx_c, cy_c, cw_c, ch_c = c_rect
                    if any(gx > cx_c and gy > cy_c and (gx+gw) < (cx_c+cw_c) and (gy+gh) < (cy_c+ch_c) for (gx, gy, gw, gh) in raw_candidates):
                        is_nested = True
                        break
                if is_nested:
                    nested_indices.append(idx)

            # --- [步骤 B: 纵向双线轨道探测] ---
            column_groups = {} 
            for s_idx in nested_indices:
                # 💡 此时 node_lookup 已经 100% 定义好了
                sx, sy, sw, sh = node_lookup[s_idx]["rect"]
                
                # 法则：从框的左右两端内部发射两根垂直线 (1/4 和 3/4 处)
                ray_left = sx + sw // 4
                ray_right = sx + (sw * 3) // 4
                
                mates = []
                for j, node_j in zone_nodes:
                    jx, jy, jw, jh = node_j["rect"]
                    # 垂直穿透判定
                    if (jx <= ray_left <= jx + jw) or (jx <= ray_right <= jx + jw):
                        mates.append(j)
                column_groups[s_idx] = mates

            # --- [步骤 C: 执行双重判定法则] ---
            final_star_set = set()
            
            # 💡 [法则 1: 复杂度熔断]
            valid_star_columns = []
            for s_idx, mates in column_groups.items():
                normal_cnt = sum(1 for m in mates if m not in nested_indices)
                if normal_cnt <= 2:
                    valid_star_columns.append(mates)
            
            # 🆕 [法则 2: 双消息仲裁] - 优先处理
            for mates in valid_star_columns:
                if len(mates) == 2:
                    seed_count = sum(1 for m in mates if m in nested_indices)
                    if seed_count == 1:
                        # 两条都不加星号，标记已处理
                        print(f"  ⚖️ [双消息仲裁] 轨道内2条消息中1条带种子，全部不加星号")
                        continue
            
            # 💡 [法则 3: 群体升级] - 处理剩余
            for mates in valid_star_columns:
                if len(mates) == 2:
                    seed_count = sum(1 for m in mates if m in nested_indices)
                    if seed_count == 1:
                        continue  # 跳过已仲裁的
                
                if any(m in nested_indices for m in mates):
                    for m in mates:
                        final_star_set.add(m)

            # --- [步骤 D: ID 最终派发与装箱] ---
            for i, node in zone_nodes:
                is_star = i in final_star_set
                if node["color"] == (0, 255, 0): # 绿框 = A类（文字）
                    suffix = "*" if (chat_mode and is_star) else ""
                    node["id"] = f"A{a_counter}{suffix}"
                    node["category"] = "A"
                    a_counter += 1
                else:  # 红/蓝框 = B类（图标/未知）
                    node["id"] = f"B{b_counter}"
                    node["category"] = "B"
                    b_counter += 1


                
                assigned_node_indices.add(i)
                final_nodes.append(node)


                # 坐标偏移与封装
                export_node = dict(node)
                export_node["rect"] = (int(node["rect"][0] + win_rect.left), 
                                       int(node["rect"][1] + win_rect.top), 
                                       int(node["rect"][2]), int(node["rect"][3]))
                flat_nodes.append(export_node)










            # 💡 将清单存入 summary_dict (与 elements_in_zone = [] 对齐)
            semantic_desc = zone_semantics.get(zid, "未知布局区块")
            summary_dict[zid] = {
                "desc": f"功能:[{semantic_desc}]",
                "rect": [int(zx + win_rect.left), int(zy + win_rect.top), int(zw), int(zh)],
                "elements": elements_in_zone
            }



        # 🚀 就是加在这里！(缩进与上面的 for z in zones 对齐)
        # 💡 [全景图保存点]：所有 Zone 处理完后，将调试底图写进磁盘






        # 🆕 在 final_nodes 构建完成后，创建总未读 A 类节点
        for badge in red_badges:
            if badge.get("is_total_unread"):
                badge_x = badge["center"][0]
                badge_y = badge["center"][1]
                badge_num = badge['number']
                

                
                # 检查这个徽章是否已经被某个 A 类节点匹配过了
                already_matched = False
                for node in final_nodes:
                    if node.get("color") == (0, 255, 0):  # A 类节点
                        nx, ny, nw, nh = node.get("rect", (0, 0, 0, 0))
                        if nx <= badge_x <= nx + nw and ny <= badge_y <= ny + nh:
                            already_matched = True
                            continue  # 👈 改成 continue，继续检查下一个


                if not already_matched:
                    # 清理 badge_num，只保留数字
                    import re
                    clean_num = re.sub(r'[^\d]', '', str(badge_num))
                    
                    # 检查这个位置是否有 B 类节点
                    existing_b_node = None
                    for node in final_nodes:
                        if node.get("category") == "B" or node.get("type") == "icon":
                            nx, ny, nw, nh = node.get("rect", (0, 0, 0, 0))
                            if abs(nx + nw//2 - badge_x) < 30 and abs(ny + nh//2 - badge_y) < 30:
                                existing_b_node = node
                                break
                    
                    total_unread_node = {
                        "id": "A_UNREAD",
                        "text": f"[{clean_num}] 跳转下一条未读区域",
                        "rect": existing_b_node.get("rect") if existing_b_node else (badge_x - 15, badge_y - 15, 30, 30),
                        "type": "text",
                        "color": (0, 255, 0),
                        "category": "A",
                        "is_total_unread": True
                    }

                    # 如果 final_nodes 中已有同位置的 B 类节点，替换掉
                    replaced = False
                    for i, node in enumerate(final_nodes):
                        if node.get("category") == "B" or node.get("type") == "icon":
                            nx, ny, nw, nh = node.get("rect", (0, 0, 0, 0))
                            if abs(nx + nw//2 - badge_x) < 30 and abs(ny + nh//2 - badge_y) < 30:
                                final_nodes[i] = total_unread_node
                                replaced = True
                                break

                    if not replaced:
                        final_nodes.append(total_unread_node)


        # 4. 兜底策略：未分配到任何 Zone 的孤儿组件 (比如悬浮窗)
        orphan_nodes = [n for i, n in enumerate(raw_nodes) if i not in assigned_node_indices]
        if orphan_nodes:
            orphan_nodes.sort(key=lambda n: (n["rect"][1] // 20, n["rect"][0]))
            for node in orphan_nodes:
                if node["color"] == (0, 255, 0):
                    node["id"] = f"A{a_counter}"
                    a_counter += 1
                else:
                    node["id"] = f"B{b_counter}"
                    b_counter += 1
                final_nodes.append(node)
       



        # 💡 [新增逻辑]：为了配合极简哨兵，我们在输出前对节点进行时空定性
        # 💡 [对话区定向定性逻辑]：优先在主脑指定的对话大区寻找最新消息
        if flat_nodes:
            latest_node = None
            
            # 1. 尝试在大脑指定的 Zone 内部寻找
            target_id = target_zone_id[0] if isinstance(target_zone_id, list) else target_zone_id
            
            if target_id and target_id in summary_dict:
                zone_info = summary_dict[target_id]
                zx, zy, zw, zh = zone_info["rect"]
                # 过滤出所有中心点落在该对话区内的节点
                nodes_in_target = [n for n in flat_nodes if zx <= (n["rect"][0]+n["rect"][2]//2) <= zx+zw and zy <= (n["rect"][1]+n["rect"][3]//2) <= zy+zh]
                if nodes_in_target:
                    # 在对话区内找最靠下的
                    latest_node = max(nodes_in_target, key=lambda n: n["rect"][1])

            # 2. 兜底：如果没有指定 Zone 或区内没东西，则使用物理屏蔽（避开底部 15% 工具栏）
            if not latest_node:
                win_limit_y = img_h * 0.85
                chat_candidates = [n for n in flat_nodes if n["rect"][1] < win_limit_y]
                if chat_candidates:
                    latest_node = max(chat_candidates, key=lambda n: n["rect"][1])

            # 3. 最终打标
            if latest_node:
                for node in flat_nodes:
                    node["is_latest"] = (node["id"] == latest_node["id"])
            else:
                for node in flat_nodes: node["is_latest"] = False











        # 分离 A 类和 B 类节点
        a_nodes = []  # 文字节点（绿色）
        b_nodes = []  # 图标/图片节点（红色/蓝色）
        
        for node in final_nodes:
            # 1. 计算绝对坐标
            abs_rect = (
                int(node["rect"][0] + win_rect.left),
                int(node["rect"][1] + win_rect.top),
                int(node["rect"][2]),
                int(node["rect"][3])
            )

            # 2. 获取元数据状态
            is_latest = node.get("is_latest", False)
            raw_text = str(node.get("text", ""))
            
            # 判断节点类型
            if node["color"] == (0, 255, 0):  # 绿框 = A类（OCR文字）
                text_content = raw_text if is_latest else raw_text.strip("[]")
                
                # 🆕 在这里添加未读数字合并
                # 找到距离这个节点最近的未读徽章
                node_center_x = node["rect"][0] + node["rect"][2] // 2
                node_center_y = node["rect"][1] + node["rect"][3] // 2
        


        

                # 🆕 未读数字合并：检查徽章是否在当前 A 类节点框内（带向下容差）
                best_badge = None
                node_rect = node["rect"]
                node_left = node_rect[0]
                node_top = node_rect[1]
                node_right = node_rect[0] + node_rect[2]
                node_bottom = node_rect[1] + node_rect[3]
                
                TOLERANCE = 5  # 向下容差5像素
                
                for badge in red_badges:
                    badge_x = badge["center"][0]
                    badge_y = badge["center"][1]
                    
                    if node_left <= badge_x <= node_right and node_top <= badge_y <= node_bottom + TOLERANCE:
                        best_badge = badge
                        break
                
                if best_badge:
                    clean_text = text_content.lstrip("[").rstrip("]")
                    # 修改：将未读数放在 id 上，text 只保留干净的文字
                    node_id = f"{node['id']}【{best_badge['number']}】"
                    text_content = clean_text
                else:
                    node_id = node["id"]
                
                a_nodes.append({
                    "id": node_id,
                    "text": text_content,
                    "rect": abs_rect,
                    "type": "text",
                    "is_latest": is_latest
                })
            else:  # 红框 = B类（图标/图片/本地基因）
                if "[图标:" in raw_text:
                    text_content = raw_text
                else:
                    text_content = "[未知交互区]"
                
                b_nodes.append({
                    "id": node["id"],
                    "text": text_content,
                    "rect": abs_rect,
                    "type": "icon",
                    "is_latest": is_latest
                })
        
        print(f"  📊 [最终统计] A类: {len(a_nodes)}, B类: {len(b_nodes)}")
        




        # 构建 Zone 信息（用于输出）
        zones_output = []
        for zid, zone_info in summary_dict.items():
            zones_output.append({
                "zone_id": zid,
                "desc": zone_info["desc"],
                "rect": zone_info["rect"],
                "elements": zone_info["elements"]
            })
        print(f"  ⏱️ [总耗时] {time.time() - t_start:.2f} 秒")  


        
        # 只保留这一个 return
        return {
            "zones": zones_output,           # CV 分区
            "a_nodes": a_nodes,              # A类文字节点
            "b_nodes": b_nodes,              # B类图标节点
            "img": img_bgr,                  # 底图
            "win_left": win_rect.left,
            "win_top": win_rect.top,
            "win_w": win_w,
            "win_h": win_h
        }
