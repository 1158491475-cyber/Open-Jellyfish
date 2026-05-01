# -*- coding: utf-8 -*-
"""
完整版技能执行器
支持两种执行模式：
1. 结构化步骤（优先使用 example 范例，失败则 LLM 兜底）
2. 自然语言回退
"""

import json
import os
import cv2
import numpy as np
import time
from typing import Dict, Any, List, Optional, Tuple

class SkillRunner:
    """完整版技能执行器"""
    
    def __init__(self, brain):
        self.brain = brain
    
    def run_skill(self, skill_name: str, params: dict = None) -> str:
        """执行技能"""
        skill_path = self._find_skill_file(skill_name)
        if not skill_path:
            return f"❌ 技能不存在：{skill_name}"
        
        with open(skill_path, 'r', encoding='utf-8') as f:
            skill = json.load(f)
        
        if params:
            skill["config"] = {**skill.get("config", {}), **params}
        
        # 判断使用哪种方式执行
        steps = skill.get("steps", [])
        workflow = skill.get("workflow", [])
        
        if steps and len(steps) > 0:
            # 新格式：steps 包含 description + example
            return self._run_smart_workflow(skill, steps)
        elif workflow and len(workflow) > 0 and workflow[0].get("action"):
            # 旧格式：兼容旧的结构化步骤
            return self._run_structured_workflow(skill, workflow)
        else:
            # 回退方式
            return self._run_fallback(skill)
    
    def _run_smart_workflow(self, skill: dict, steps: List[dict]) -> str:
        """
        执行智能工作流
        每步包含 description 和 example
        优先尝试 example，失败则根据 description 动态决策
        """
        print(f"\n🎬 [技能执行] {skill.get('skill_name', '未知技能')} - 共 {len(steps)} 步")
        
        for i, step in enumerate(steps, 1):
            description = step.get("description", "")
            example = step.get("example", {})
            
            print(f"\n{'='*50}\n📍 第{i}步: {description}")
            
            # 尝试执行这一步
            success, result = self._execute_step(description, example)
            
            if not success:
                return f"❌ 第{i}步执行失败：{result}"
            
            print(f"      ✅ 执行成功")
            time.sleep(0.5)
        
        return f"✅ 技能「{skill.get('skill_name', '未知技能')}」执行完成！"
    
    def _execute_step(self, description: str, example: dict) -> Tuple[bool, str]:
        """
        执行单个步骤
        优先尝试 example 中的方法
        """
        # 方式1：尝试使用 example 中的范例
        if example and example.get("method"):
            method = example.get("method")
            target = example.get("target", {})
            input_text = example.get("input", "")
            
            # 根据 target 中的特征定位
            target_pos = self._locate_by_features(target)
            
            if target_pos:
                # 找到了，执行操作
                try:
                    self._execute_action(method, target_pos, input_text, description)
                    return True, "成功"
                except Exception as e:
                    print(f"      ⚠️ 范例执行失败：{e}，尝试动态决策")
            else:
                print(f"      ⚠️ 未找到范例目标，尝试动态决策")
        
        # 方式2：动态决策（调用 LLM 根据 description 执行）
        try:
            result = self._dynamic_execute(description)
            if result:
                return True, "成功"
            return False, "动态执行失败"
        except Exception as e:
            return False, str(e)
    




    def _locate_by_features(self, target: dict) -> Optional[Tuple[int, int]]:
        """
        根据目标特征定位
        target 格式：{"id": "A1", "text": "搜索", "type": "text"}
        id 仅作为参考，实际以 text 为主要匹配依据
        """
        if not target:
            return None
        
        target_text = target.get("text", "")
        target_type = target.get("type", "text")
        
        if not target_text:
            return None
        
        # 确保目标窗口已锁定
        if not self.brain.target_window:
            print("  ⚠️ 未锁定目标窗口")
            return None
        
        # 扫描当前屏幕
        cv_result = self.brain.eyes.scan_screen(
            self.brain.target_window,
            app_name=self.brain.current_app_name,
            chat_mode=False
        )
        
        if not cv_result:
            return None
        
        # 根据类型查找
        if target_type == "text":
            # 优先精确匹配，再模糊匹配
            for node in cv_result.get("a_nodes", []):
                node_text = node.get("text", "").strip("[]")
                if node_text == target_text:
                    rect = node.get("rect")
                    if rect:
                        return (rect[0] + rect[2] // 2, rect[1] + rect[3] // 2)
            
            for node in cv_result.get("a_nodes", []):
                node_text = node.get("text", "").strip("[]")
                if target_text in node_text:
                    rect = node.get("rect")
                    if rect:
                        print(f"      🎯 模糊匹配到: '{node_text}'")
                        return (rect[0] + rect[2] // 2, rect[1] + rect[3] // 2)



        
        elif target_type == "icon":
            matched = self.brain.eyes._run_cv_templates(
                cv2.cvtColor(cv_result.get("img", np.zeros((100,100,3), dtype=np.uint8)), cv2.COLOR_BGR2GRAY),
                self.brain.current_app_name
            )
            for node in matched:
                node_text = node.get("text", "").strip("[]")
                if target_text in node_text or node_text == target_text:
                    rect = node.get("rect")
                    if rect:
                        return (rect[0] + rect[2] // 2, rect[1] + rect[3] // 2)
        
        return None
    
    def _execute_action(self, method: str, pos: Tuple[int, int], input_text: str, description: str):
        """执行具体的动作"""
        if method == "CLICK":
            self.brain.muscle.execute("ui_click", {"x": pos[0], "y": pos[1]})
            time.sleep(0.5)
        elif method == "DOUBLE_CLICK":
            self.brain.muscle.execute("ui_double_click", {"x": pos[0], "y": pos[1]})
            time.sleep(0.5)
        elif method == "TYPE":
            self.brain.muscle.execute("ui_click", {"x": pos[0], "y": pos[1]})
            time.sleep(0.3)
            self.brain.muscle.execute("ui_type", {"text": input_text})
            time.sleep(0.3)
        else:
            # 未知动作，用 description 动态执行
            self._dynamic_execute(description)
    
    def _dynamic_execute(self, description: str) -> bool:
        """动态执行：调用 LLM 根据描述执行"""
        def dummy_reply(msg_id, text):
            print(f"      📢 {text}")
        
        result = self.brain.execute_task(description, None, dummy_reply, mode="short")
        return result is not None and result.get("success", False)
    
    def _run_structured_workflow(self, skill: dict, workflow: List[dict]) -> str:
        """旧格式兼容：直接执行结构化步骤"""
        print(f"\n🎬 [技能执行] {skill['skill_name']} - 共 {len(workflow)} 步")
        
        for step in workflow:
            order = step.get("order", 0)
            action = step.get("action")
            target = step.get("target")
            input_text = step.get("input", "")
            description = step.get("description", "")
            
            print(f"  📍 第{order}步: {description}")
            
            target_pos = self._locate_by_features(target) if target else None
            
            if not target_pos:
                # 找不到，尝试动态执行
                print(f"      ⚠️ 未找到目标，尝试动态决策")
                if self._dynamic_execute(description):
                    continue
                return f"❌ 第{order}步失败：无法定位且动态执行失败"
            
            try:
                self._execute_action(action, target_pos, input_text, description)
            except Exception as e:
                return f"❌ 第{order}步执行异常：{e}"
        
        return f"✅ 技能「{skill.get('skill_name', '')}」执行完成！"
    
    def _run_fallback(self, skill: dict) -> str:
        """回退方式：拼成一句话交给 execute_task"""
        steps_desc = "；".join([step.get("description", "") for step in skill.get("steps", [])])
        if not steps_desc:
            steps_desc = "；".join([step.get("description", "") for step in skill.get("workflow", [])])
        if not steps_desc:
            steps_desc = skill.get("description", f"执行技能 {skill.get('skill_name', '')}")
        
        def dummy_reply(msg_id, text):
            print(f"[技能执行] {text}")
        
        self.brain.execute_task(steps_desc, "skill_runner", dummy_reply, mode="long")
        return f"✅ 技能「{skill.get('skill_name', '')}」已开始执行。"
    
    def _find_skill_file(self, skill_name: str) -> str:
        """查找技能文件（支持子文件夹结构）"""
        base_dir = os.path.join(os.path.dirname(__file__), '../skills/user_skills')
        base_dir = os.path.abspath(base_dir)
        
        safe_name = skill_name.replace(' ', '_')
        filename = safe_name + ".json"
        
        folder_path = os.path.join(base_dir, safe_name)
        filepath = os.path.join(folder_path, filename)
        if os.path.exists(filepath):
            return filepath
        
        filepath = os.path.join(base_dir, filename)
        if os.path.exists(filepath):
            return filepath
        
        return None