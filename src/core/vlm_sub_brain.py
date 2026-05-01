# -*- coding: utf-8 -*-
import cv2
import numpy as np
import base64
import requests
import json
import os
import time
import threading
import re

class VLMSubBrain:
    """
    多模态进化副脑 (The Evolution Sub-Brain)
    负责在后台静默分析未知图标，截取并保存到本地基因库，实现系统的自动进化。
    """
    def __init__(self):
        import sys, os
        sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))
        import config
        
        # 💡 从 config 独立读取副脑专属的 VLM 配置，并绑定到 self 实例上！
        self.api_key = config.VLM_API_KEY
        self.api_url = config.VLM_API_URL
        self.model_name = config.VLM_MODEL_NAME 
        
        self.ui_lib_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../data/ui_library/apps'))
        os.makedirs(self.ui_lib_dir, exist_ok=True)

        print("  🧠 [副脑] 多模态进化引擎挂载完毕！等待未知 UI 盲区输入...")

    def _encode_image(self, img_numpy):
        is_success, buffer = cv2.imencode(".jpg", img_numpy)
        if is_success:
            return base64.b64encode(buffer).decode('utf-8')
        return ""

    def _update_apps_manifest(self):
        """💡 自动化资产盘点：扫描所有应用文件夹，生成总表"""
        try:
            manifest_path = os.path.join(self.ui_lib_dir, "apps_manifest.json")
            apps_list = {}
            
            # 遍历 apps 目录下所有的子文件夹
            for app_name in os.listdir(self.ui_lib_dir):
                app_path = os.path.join(self.ui_lib_dir, app_name)
                if os.path.isdir(app_path):
                    # 统计该应用已有的资产数量
                    files = os.listdir(app_path)
                    icon_count = len([f for f in files if f.endswith('.png')])
                    has_ui_map = any(f.endswith('_ui.json') for f in files)
                    has_zone_map = 'zone_map.json' in files
                    
                    apps_list[app_name] = {
                        "last_seen": time.strftime("%Y-%m-%d %H:%M:%S"),
                        "icon_assets": icon_count,
                        "status": "Ready" if (has_ui_map and has_zone_map) else "Mapping",
                        "path": f"./{app_name}/"
                    }
            
            manifest_data = {
                "total_apps": len(apps_list),
                "last_global_update": time.strftime("%Y-%m-%d %H:%M:%S"),
                "registered_apps": apps_list
            }
            
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest_data, f, ensure_ascii=False, indent=4)

            
        except Exception as e:
            print(f"  ⚠️ 更新应用总表失败: {e}")

    def _find_similar_icon(self, crop_img, app_dir, threshold=0.85):
        """在已有图标中查找相似图片"""
        try:
            if not os.path.exists(app_dir):
                return None
            
            icon_files = [f for f in os.listdir(app_dir) if f.endswith('.png')]
            
            for icon_file in icon_files:
                icon_path = os.path.join(app_dir, icon_file)
                existing_img = cv2.imread(icon_path, cv2.IMREAD_GRAYSCALE)
                if existing_img is None:
                    continue
                
                # 统一尺寸
                existing_img = cv2.resize(existing_img, (64, 64))
                current_img = cv2.resize(crop_img, (64, 64))
                
                # 计算相似度（直方图比较）
                hist_current = cv2.calcHist([current_img], [0], None, [256], [0, 256])
                hist_existing = cv2.calcHist([existing_img], [0], None, [256], [0, 256])
                similarity = cv2.compareHist(hist_current, hist_existing, cv2.HISTCMP_CORREL)
                
                if similarity > threshold:
                    return {"name": icon_file.replace('.png', ''), "file": icon_file}
            
            return None
        except Exception as e:
            print(f"  ⚠️ [去重检测失败] {e}")
            return None

    def _update_icon_name(self, app_dir, old_file, new_name):
        """更新 JSON 中的图标名称（如果新名称更优）"""
        try:
            app_name = os.path.basename(app_dir)
            gene_json_path = os.path.join(app_dir, f"{app_name}_ui.json")
            
            if not os.path.exists(gene_json_path):
                return
            
            with open(gene_json_path, "r", encoding="utf-8") as f:
                gene_data = json.load(f)
            
            updated = False
            for item in gene_data:
                if item.get("image_path", "").endswith(old_file):
                    old_text = item.get("text", "")
                    # 如果新名称不是 "unknown" 且旧名称是 "unknown"，更新
                    if "unknown" in old_text and "unknown" not in new_name:
                        item["text"] = f"[图标:{new_name}]"
                        updated = True
                        print(f"  📝 [更新名称] {old_text} → [图标:{new_name}]")
                    break
            
            if updated:
                with open(gene_json_path, "w", encoding="utf-8") as f:
                    json.dump(gene_data, f, ensure_ascii=False, indent=4)
        except Exception as e:
            print(f"  ⚠️ [更新名称失败] {e}")





    def _create_icons_collage(self, unknown_rects, bgr_img, win_left, win_top, cols=5):
        """
        重构版本：等比例拼图，移除冗余红框，修复 text 变量未定义报错
        """
        import re  # 确保导入了 re
        icons = []
        ids = []
        cell_w, cell_h = 100, 120  
        icon_max_size = 80         

        # 排序确保每次拼图顺序一致
        try:
            sorted_keys = sorted(unknown_rects.keys(), key=lambda x: int(re.sub(r'\D', '', str(x))))
        except:
            sorted_keys = list(unknown_rects.keys())

        for uid in sorted_keys:
            x, y, w, h = unknown_rects[uid]
            rx, ry = x - win_left, y - win_top
            
            # 裁剪干净的图标素材
            crop = bgr_img[max(0, ry):ry+h, max(0, rx):rx+w]
            
            if crop.size > 0:
                # 等比例缩放防止比例失衡
                scale = min(icon_max_size/w, icon_max_size/h)
                nw, nh = int(w * scale), int(h * scale)
                icon_resized = cv2.resize(crop, (nw, nh))

                # 创建纯白底色的格子
                cell = np.ones((cell_h, cell_w, 3), dtype=np.uint8) * 255
                
                # 图标居中放置
                y_offset = (icon_max_size - nh) // 2 + 10
                x_offset = (cell_w - nw) // 2
                cell[y_offset:y_offset+nh, x_offset:x_offset+nw] = icon_resized
                
                # --- 智能编号逻辑 ---
                uid_str = str(uid)
                # 确保 text 一定被定义
                if uid_str.upper().startswith('B'):
                    display_text = uid_str
                else:
                    display_text = f"B{uid_str}"
                
                # --- 绘制编号 ---
                font = cv2.FONT_HERSHEY_SIMPLEX
                text_size = cv2.getTextSize(display_text, font, 0.4, 1)[0]
                text_x = (cell_w - text_size[0]) // 2
                cv2.putText(cell, display_text, (text_x, cell_h - 15), font, 0.4, (0, 0, 255), 1)
                
                icons.append(cell)
                ids.append(uid)

        if not icons: return None, []

        # 拼接网格
        rows = (len(icons) + cols - 1) // cols
        collage = np.ones((rows * cell_h, cols * cell_w, 3), dtype=np.uint8) * 255
        
        for idx, icon_cell in enumerate(icons):
            row, col = idx // cols, idx % cols
            collage[row*cell_h:(row+1)*cell_h, col*cell_w:(col+1)*cell_w] = icon_cell

        # 绘制浅灰色全局网格线
        grid_color = (220, 220, 220) 
        for r in range(rows + 1):
            cv2.line(collage, (0, r * cell_h), (cols * cell_w, r * cell_h), grid_color, 1)
        for c in range(cols + 1):
            cv2.line(collage, (c * cell_w, 0), (c * cell_w, rows * cell_h), grid_color, 1)
        
        # 记录拼图记录用于 VLM 溯源
        try:
            log_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../logs/vision_records'))
            os.makedirs(log_dir, exist_ok=True)
            collage_path = os.path.join(log_dir, f"icons_collage_{time.strftime('%Y%m%d_%H%M%S')}.jpg")
            cv2.imencode(".jpg", collage)[1].tofile(collage_path)
        except: pass
        
        return collage, ids



    def _get_vlm_cognition_with_collage(self, collage_img, ui_summary, app_name, icon_ids):
        """使用拼图方式识别图标"""
        
        # 编码拼图
        encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), 75]
        success, buffer = cv2.imencode(".jpg", collage_img, encode_param)
        if not success:
            return {}
        b64_img = base64.b64encode(buffer).decode('utf-8')
        
        # 构建 prompt（只传文字信息）
        prompt = f"""你是一个顶级的 UI 测绘专家。下面是【{app_name}】的界面信息。

【界面布局大区 (Zone) 信息】:
{json.dumps(ui_summary, ensure_ascii=False, indent=2)}

【需要识别的未知 UI 图标】:
拼图中每个图标下方标有编号（如 B1, B2, B3...），共 {len(icon_ids)} 个图标。
请根据图标的外观，结合其在界面中的位置（参考 Zone 信息）和周围的文字信息，推断每个图标的功能。

【重要规则】:
1. 只识别属于软件自身 UI 的功能按键（如：搜索、设置、发送、文件等）
2. 绝不识别头像、表情包、用户发送的图片/视频、二维码
3. 先判断 Zone 分区的功能，再根据视觉推断图标功能
4. 如果实在无法判断，返回 "unknown"

【测绘任务】：
正确识别每个编号图标的功能。

严格返回以下 JSON 格式：
{{
  "icons": {{"B1": "搜索", "B2": "主菜单", "B3": "发送"}}
}}

只输出 JSON，不要输出其他内容。"""

        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
        
        # 根据模型决定是否使用 response_format
        supports_json_format = "doubao" not in self.model_name.lower()
        
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}}
                ]}
            ],
            "temperature": 0.1
        }
        
        


        # 只有支持的模型才添加 response_format
        if supports_json_format:
            payload["response_format"] = {"type": "json_object"}

        try:
            log_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../logs'))
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, f'vlm_insight_{time.strftime("%Y%m%d")}.log')
            
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(f"\n\n{'='*50}\n🕒 [副脑发起请求-拼图模式] 时间: {time.strftime('%H:%M:%S')}\n")
                f.write(f"🎯 [目标应用]: {app_name}\n")
                f.write(f"📤 [图标数量]: {len(icon_ids)}\n")
                f.write(f"📝 [Prompt]:\n{prompt}\n")
                f.write(f"{'-'*50}\n")

            res = requests.post(self.api_url, headers=headers, json=payload, timeout=120)
            
            if res.status_code == 200:
                res_content = res.json()['choices'][0]['message']['content'].strip()
                with open(log_file, 'a', encoding='utf-8') as f:
                    f.write(f"📥 [VLM 回复]:\n{res_content}\n{'='*50}\n")
                
                match = re.search(r'(\{.*\})', res_content, re.DOTALL)
                if match:
                    return json.loads(match.group(1))
                else:
                    print("  ⚠️ [副脑解析警告]: 未找到有效 JSON")
                    return {}
            else:
                with open(log_file, 'a', encoding='utf-8') as f:
                    f.write(f"❌ [HTTP 错误]: {res.status_code}\n")
                print(f"  ⚠️ [副脑通信异常]: HTTP {res.status_code}")
                return {}
        except Exception as e:
            print(f"  ⚠️ [副脑异常]: {e}")
            return {}






    def _get_vlm_cognition(self, base64_image, app_name, extra_context=None):
        """向 VLM 发起询问 (带垃圾过滤与大区定性指令，支持增强上下文)"""
        
        # 构建增强的上下文描述
        context_text = ""
        if extra_context:
            zones = extra_context.get("zones", [])
            all_elements = extra_context.get("all_elements", [])
            
            context_text = f"应用名称: {app_name}\n\n"
            




            # 添加 Zone 信息
            if zones:
                context_text += "【界面布局大区 (Zone) 信息】:\n"

                for z in zones:
                    # 💡 类型安全：兼容字典和字符串两种格式
                    if isinstance(z, dict):
                        zone_id = z.get("zone_id", "Unknown")
                        rect = z.get("rect", [0, 0, 0, 0])
                    else:
                        # 如果传入的是字符串（zone_id），跳过或使用占位符
                        zone_id = str(z)
                        rect = [0, 0, 0, 0]
                    
                    # 安全解包
                    try:
                        if len(rect) >= 4:
                            zx, zy, zw, zh = rect[0], rect[1], rect[2], rect[3]
                        else:
                            zx, zy, zw, zh = 0, 0, 0, 0
                    except:
                        zx, zy, zw, zh = 0, 0, 0, 0
                    
                    context_text += f"- {zone_id}: 屏幕位置 [{zx}, {zy}, {zw}, {zh}]\n"
                context_text += "\n"





            
            # 添加已识别的文字元素 (A 类)
            if all_elements:
                context_text += "【已识别的文字元素 (A 类) 及所属 Zone】:\n"
                for elem in all_elements:
                    if elem.get("type") == "ocr_text":
                        elem_id = elem.get("id", "?")
                        text = elem.get("text", "")
                        # 查找所属 Zone
                        zone_id = "未知"
                        if zones:
                            cx = elem["rect"][0] + elem["rect"][2]//2
                            cy = elem["rect"][1] + elem["rect"][3]//2
                            for z in zones:
                                zx, zy, zw, zh = z["rect"]
                                if zx <= cx <= zx+zw and zy <= cy <= zy+zh:
                                    zone_id = z.get("zone_id", "未知")
                                    break
                        context_text += f"  {elem_id}: \"{text}\" (位于 {zone_id})\n"
                context_text += "\n"
            
            context_text += "【需要识别的未知 UI 图标 (B 类)】: 图上红色框标记的图标，每个框旁有编号，请结合其所在大区和相邻文字推断功能。\n"
        else:
            # 兼容旧调用
            context_text = f"应用名称: {app_name}\n\n【需要识别的未知 UI 图标】: 图上红色框标记的图标，每个框旁有编号。\n"
        
        prompt = f"""你是一个顶级的 UI 测绘专家。下面是【{app_name}】的完整界面信息。

{context_text}

【重要规则】:
1. 只识别属于软件自身 UI 的功能按键（如：搜索、设置、发送、文件等）。
2. 绝不识别头像、表情包、用户发送的图片/视频、二维码。
3. 先判断 Zone 分区的功能，再根据视觉提供的各类信息以及你对分区的判断，推断未知图标的功能。

【测绘任务】：
正确识别红色框的图标功能并且命名。

严格返回以下 JSON 格式：
{{
  "icons": {{"ID_50": "搜索", "ID_51": "主菜单"}}
}}"""

        # 💡 使用绑定的副脑专属 API 配置发送请求
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
        
        # 根据模型决定是否使用 response_format
        supports_json_format = "doubao" not in self.model_name.lower()
        
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_image}"}}]}
            ],
            "temperature": 0.1
        }
        
        # 只有支持的模型才添加 response_format
        if supports_json_format:
            payload["response_format"] = {"type": "json_object"}

        try:
            import time, os, re
            # 💡 1. 记录黑匣子日志 (请求发出)
            log_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../logs'))
            os.makedirs(log_dir, exist_ok=True)
            log_file = os.path.join(log_dir, f'vlm_insight_{time.strftime("%Y%m%d")}.log')
            
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(f"\n\n{'='*50}\n🕒 [副脑发起请求] 时间: {time.strftime('%H:%M:%S')}\n")
                f.write(f"🎯 [目标应用]: {app_name}\n📤 [Prompt]:\n{prompt}\n{'-'*50}\n")

            # 延长一点超时时间，以防多模态大模型思考较慢
            res = requests.post(self.api_url, headers=headers, json=payload, timeout=300)
            
            # 💡 2. 尝试获取返回文本并记录黑匣子
            if res.status_code == 200:
                res_content = res.json()['choices'][0]['message']['content'].strip()
                with open(log_file, 'a', encoding='utf-8') as f:
                    f.write(f"📥 [VLM 原始回复]:\n{res_content}\n{'='*50}\n")
                
                # 💡 3. 增强 JSON 解析：暴力剥离 Markdown 代码块 (防止直接 loads 报错)
                match = re.search(r'(\{.*\})', res_content, re.DOTALL)
                if match:
                    return json.loads(match.group(1))
                else:
                    print("  ⚠️ [副脑解析警告]: VLM 返回的内容未包含有效的 JSON 对象！")
                    return {}
            else:
                with open(log_file, 'a', encoding='utf-8') as f:
                    f.write(f"❌ [HTTP 错误]: {res.status_code}\n[内容]: {res.text}\n{'='*50}\n")
                print(f"  ⚠️ [副脑通信异常]: HTTP {res.status_code}")
                return {}

        except Exception as e:
            print(f"  ⚠️ [副脑底层异常]: {e}")
            try:
                with open(log_file, 'a', encoding='utf-8') as f:
                    f.write(f"❌ [代码崩溃或超时]: {e}\n{'='*50}\n")
            except: pass
            return {}



    def run_evolution_task_async(self, bgr_img, unknown_rects, win_left, win_top, app_name, extra_context=None):
        """
        开启新线程，进行后台静默进化。
        集成：ID强对齐、相对坐标存储、归一化比例、大区定性、错误拦截。
        """
        def task():
            print(f"\n  🌌 [副脑觉醒] 发现 {len(unknown_rects)} 个未知形态，开始后台静默双重测绘...")
            t_start = time.time()
            
            # 💡 关键修复：获取当前窗口截图的宽高，用于计算归一化坐标 pos_ratio
            win_h, win_w = bgr_img.shape[:2] 

            # 1. 立即写入时间戳（用于冷却期判断）
            app_dir = os.path.join(self.ui_lib_dir, app_name)
            os.makedirs(app_dir, exist_ok=True)
            stamp_path = os.path.join(app_dir, ".scan_stamp")
            with open(stamp_path, "w", encoding="utf-8") as f:
                f.write(f"{time.time()}\n")
                f.write(f"# 上次扫描: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"# 下次解禁: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() + 1296000))}\n")
            
            # 2. 准备拼图（无红框、编号外置版本）
            collage_img, icon_ids = self._create_icons_collage(unknown_rects, bgr_img, win_left, win_top, cols=5)
            
            if collage_img is None:
                print("  🌌 [副脑休眠] 无有效图标可识别")
                return
            
            # 3. 准备 UI 布局摘要（供 VLM 认知参考）
            ui_summary = {}
            if extra_context and "zones" in extra_context:
                for z in extra_context["zones"]:
                    if isinstance(z, dict):
                        zid = z.get("zone_id", "Unknown")
                        ui_summary[zid] = {
                            "rect": z.get("rect", [0, 0, 0, 0]),
                            "desc": z.get("desc", ""),
                            "elements": z.get("elements", [])  # 🚀 包含 A 类文字信息
                        }
            
            # 4. 调用 VLM 进行多模态识别
            cognition_dict = self._get_vlm_cognition_with_collage(collage_img, ui_summary, app_name, icon_ids)
            
            if not cognition_dict:
                print("  🌌 [副脑休眠] 未能获取有效认知。")
                return

            icons_dict = cognition_dict.get("icons", {})
            zones_dict = cognition_dict.get("zones", {})

            # --- 5. 刻画本地 JSON 地图 ---
            
            # 5.1 保存图标基因 (图片 + JSON)
            saved_count = 0
            gene_json_path = os.path.join(app_dir, f"{app_name}_ui.json")
            gene_data = []
            if os.path.exists(gene_json_path):
                try:
                    with open(gene_json_path, "r", encoding="utf-8") as f:
                        gene_data = json.load(f)
                except: pass

            for vlm_id, icon_name in icons_dict.items():
                # 过滤无法判断的未知图标
                if not icon_name or "unknown" in icon_name.lower():
                    continue

                # ID 匹配与转换逻辑 (B1 -> 1)
                uid_str = vlm_id.lstrip('B') if vlm_id.startswith('B') else vlm_id
                target_uid = None
                if vlm_id in unknown_rects:
                    target_uid = vlm_id
                elif uid_str in unknown_rects:
                    target_uid = uid_str
                elif uid_str.isdigit() and int(uid_str) in unknown_rects:
                    target_uid = int(uid_str)

                if target_uid is not None:
                    x, y, w, h = unknown_rects[target_uid]
                    rx, ry = x - win_left, y - win_top
                    
                    safe_name = "".join(c for c in icon_name if c.isalnum() or c in ('_', '-'))
                    crop_img = bgr_img[max(0, ry):ry+h, max(0, rx):rx+w]

                    if crop_img.size > 0:
                        # 相似度去重检查
                        existing_icon = self._find_similar_icon(crop_img, app_dir, threshold=0.85)
                        if existing_icon:
                            self._update_icon_name(app_dir, existing_icon["file"], icon_name)
                        else:
                            # 确定为新图标，保存 PNG
                            safe_filename = f"{safe_name}.png"
                            save_path = os.path.join(app_dir, safe_filename)
                            if not os.path.exists(save_path):
                                cv2.imencode(".png", crop_img)[1].tofile(save_path)
                                print(f"  ✅ [进化成功] 新基因入库: {safe_name}")
                            
                            # 构建包含“A4纸”归一化比例的条目
                            new_item = {
                                "element_id": f"{vlm_id}", # 直接存为 B1 格式，对齐拓扑 
                                "text": f"[图标:{safe_name}]",
                                "type": "cv_icon",
                                "image_path": f"{app_name}/{safe_filename}",
                                "relative_rect": [rx, ry, w, h],
                                "pos_ratio": [round(rx / win_w, 4), round(ry / win_h, 4)]
                            }
                            
                            if not any(item.get("text") == f"[图标:{safe_name}]" for item in gene_data):
                                gene_data.append(new_item)
                                saved_count += 1

            if gene_data:
                with open(gene_json_path, "w", encoding="utf-8") as f:
                    json.dump(gene_data, f, ensure_ascii=False, indent=4)

            # 5.2 保存大区(Zone)语义定性地图 (必须放在 task 内)
            if zones_dict:
                zone_map_path = os.path.join(app_dir, "zone_map.json")
                existing_zones = {}
                if os.path.exists(zone_map_path):
                    try:
                        with open(zone_map_path, "r", encoding="utf-8") as f:
                            existing_zones = json.load(f)
                    except: pass
                
                # 增量更新大区信息
                existing_zones.update(zones_dict)
                with open(zone_map_path, "w", encoding="utf-8") as f:
                    json.dump(existing_zones, f, ensure_ascii=False, indent=4)

            self._update_apps_manifest()
            print(f"  🌌 [副脑进化完毕] 耗时 {time.time()-t_start:.1f}s。写入 {saved_count} 个拓扑基因，定性 {len(zones_dict)} 个功能大区！")

        # 启动异步后台任务
        threading.Thread(target=task, daemon=True).start()