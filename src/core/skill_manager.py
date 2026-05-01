# -*- coding: utf-8 -*-

import os
import json

class SkillManager:
    def __init__(self):
        # 自动定位到 src/skills/ 目录（战术技能）
        self.skills_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../skills'))
        self.skill_vault = []
        self._load_all_skills()
        self._load_user_skills()   # 加载用户录制的技能

    def _load_all_skills(self):
        """将硬盘里的 JSON 技能卡片全量加载到内存"""
        if not os.path.exists(self.skills_dir):
            os.makedirs(self.skills_dir)
            print(f"  [技能管家] 📂 初始化了新的技能基因库: {self.skills_dir}")
            return

        print(f"  [技能管家] 📁 扫描目录: {self.skills_dir}")  # 添加
        for filename in os.listdir(self.skills_dir):
            print(f"     发现文件: {filename}")  # 添加
            if filename.endswith('.json'):
                filepath = os.path.join(self.skills_dir, filename)
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        skill_data = json.load(f)
                        self.skill_vault.append(skill_data)
                        print(f"  ✅ [加载] {filename} 成功")  # 添加
                except Exception as e:
                    print(f"  [技能管家] ⚠️ 加载技能卡片 {filename} 失败: {e}")
        
        print(f"  🔌 [技能管家] 成功挂载 {len(self.skill_vault)} 个战术技能模块！")

    def _load_user_skills(self):
        """加载用户录制的技能（user_skills 子目录）"""
        user_skills_dir = os.path.join(self.skills_dir, 'user_skills')
        if not os.path.exists(user_skills_dir):
            return
        
        for filename in os.listdir(user_skills_dir):
            if filename.endswith('.json'):
                filepath = os.path.join(user_skills_dir, filename)
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        skill_data = json.load(f)
                        self.skill_vault.append(skill_data)
                except Exception as e:
                    print(f"  [技能管家] ⚠️ 加载用户技能 {filename} 失败: {e}")

    def retrieve_skills(self, user_goal, top_k=2):
        """
        核心路由：根据用户的 Goal 唤醒最相关的潜意识技能
        """
        if not self.skill_vault:
            return []

        activated_skills = []
        goal_lower = user_goal.lower()

        for skill in self.skill_vault:
            score = 0
            # 战术技能使用 trigger_keywords
            for kw in skill.get('trigger_keywords', []):
                if kw.lower() in goal_lower:
                    score += 1
            # 用户技能使用 skill_name
            skill_name = skill.get('skill_name', '')
            if skill_name and skill_name.lower() in goal_lower:
                score += 2
            
            if score > 0:
                activated_skills.append((score, skill))

        activated_skills.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in activated_skills[:top_k]]



    def get_skills_by_app(self, app_name):
        """
        根据应用名称，返回所有绑定了该应用的技能
        需要在技能 JSON 中添加 "app_bindings": ["微信", "WeChat", ...] 字段
        """
        if not self.skill_vault:
            return None
        
        matched = []
        for skill in self.skill_vault:
            app_bindings = skill.get("app_bindings", [])
            if app_name in app_bindings:
                matched.append(skill)
        
        return matched if matched else None





    def get_tactics(self, user_goal):
        matched_skills = self.retrieve_skills(user_goal)
        if not matched_skills:
            return ""

        injected_tactics = ""
        for skill in matched_skills:
            skill_name = skill.get("skill_name", "未知技能")
            tactics_list = skill.get("tactics", [])
            knowledge_data = skill.get("knowledge_data", {})
            
            injected_tactics += f"\n【{skill_name}】\n"
            
            # 输出知识数据
            if knowledge_data:
                injected_tactics += "\n📊 **知识数据**：\n"
                injected_tactics += json.dumps(knowledge_data, ensure_ascii=False, indent=2)
                injected_tactics += "\n"
            
            # 输出行为准则
            if tactics_list:
                injected_tactics += "\n📋 **行为准则**：\n"
                for tactic in tactics_list:
                    injected_tactics += f"- {tactic}\n"
            
            injected_tactics += "\n"

        return injected_tactics