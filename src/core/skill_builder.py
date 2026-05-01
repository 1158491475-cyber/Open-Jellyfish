# -*- coding: utf-8 -*-
"""
通用技能训练系统 v7.0
- 用户给技能起名 → 创建专属文件夹
- 配置技能知识（自动读取文档阅读区 / LLM引导 / 跳过）
- 录制操作流程（LLM 全程参与，准确区分操作指令与聊天）
- 支持回退到任意步骤、修改步骤、删除步骤
- 循环/条件建议与应用
- 智能回复：不保存固定回复内容，执行时动态生成
- 最终生成标准 JSON 技能文件
"""

import json
import os
import time
import shutil
import re
import traceback

class SkillBuilder:
    def __init__(self, brain):
        self.brain = brain
        self.conversation_history = []

        # 技能核心数据
        self.skill_name = ""
        self.skill_folder = ""
        self.workflow = []
        self.is_finished = False

        # 状态机
        self.state = "naming"         # naming, manual_config, recording, reviewing
        self.recording_mode = False
        self.current_step_order = 1
        self.pending_confirmation = None
        self.pending_suggestion = None
        self.dialog_context = []       # 对话引导时的上下文
        self.pending_skill_data = None   # 暂存的技能数据
        self.pending_app_selection = False  # 等待用户选择应用
        self.readonly_mode = False  # 新增

        # LLM 配置
        self.llm_api_key = getattr(self.brain, 'llm_api_key', None) or self._get_config("LLM_API_KEY")
        self.llm_api_url = getattr(self.brain, 'llm_api_url', None) or self._get_config("LLM_API_BASE_URL")
        self.llm_model = getattr(self.brain, 'llm_model', None) or self._get_config("LLM_MODEL_NAME")

        # 文档阅读区路径
        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../'))
        self.docs_folder = os.path.join(project_root, "文档阅读区")
        os.makedirs(self.docs_folder, exist_ok=True)

        # 技能根目录
        self.skills_root = os.path.join(os.path.dirname(__file__), '../skills/user_skills')
        os.makedirs(self.skills_root, exist_ok=True)

    def _get_config(self, key: str) -> str:
        try:
            import config
            return getattr(config, key, "")
        except:
            return ""

    def process_input(self, user_input: str) -> str:
        user_input = user_input.strip()
        self.conversation_history.append({"role": "user", "content": user_input})

        if user_input in ["结束创建技能", "退出"]:
            return self._force_exit()

        # 等待用户选择应用（最高优先级）
        if self.pending_app_selection:
            return self._handle_app_selection(user_input)

        if self.state == "naming":
            return self._handle_naming(user_input)
        if self.state == "manual_config":
            return self._handle_manual_config(user_input)
        if self.state == "recording":
            return self._handle_recording_state(user_input)
        if self.state == "reviewing":
            return self._handle_review(user_input)

        return "内部错误：未知状态"

    # ==================== 命名阶段 ====================
    def _handle_naming(self, user_input: str) -> str:
        if not user_input:
            return "请给这个技能起个名字（例如：客服自动报价）。"
        self.skill_name = user_input[:50].strip()
        safe_name = self._safe_filename(self.skill_name)
        self.skill_folder = os.path.join(self.skills_root, safe_name)
        os.makedirs(self.skill_folder, exist_ok=True)
        self._save_skill_file()
        self.state = "manual_config"
        return self._ask_skill_config()

    def _ask_skill_config(self) -> str:
        return f"""✅ 已创建技能「{self.skill_name}」
📁 技能文件夹：{self.skill_folder}

**第二步：配置技能知识**
技能知识用于指导 AI 理解你的业务需求。

请选择以下方式之一：
1️⃣ **自动读取**：如果你已经有文档（规则、报价表、操作手册等），请将它们放入：
   `{self.docs_folder}`
   然后回复“读取文档”
2️⃣ **AI 引导**：如果没有现成文档，回复“引导我建立”
3️⃣ **跳过**：暂时不需要配置知识，直接开始录制操作（回复“跳过”）

💡 你也可以说“改名”、“返回上一步”、“查看状态”等。
"""

    # ==================== 手册配置阶段 ====================
    def _handle_manual_config(self, user_input: str) -> str:
        if user_input == "读取文档":
            return self._auto_read_docs()
        if user_input == "引导我建立":
            return self._start_dialog_building()
        if user_input == "跳过":
            self.state = "recording"
            return "已跳过知识配置，现在进入录制阶段。请描述第一步操作。"

        return self._handle_manual_config_with_llm(user_input)

    def _handle_manual_config_with_llm(self, user_input: str) -> str:
        prompt = f"""你是技能创建助手。用户正在配置技能知识，当前技能名称是「{self.skill_name}」。

【用户输入】：{user_input}

你可以执行的操作：
1. 修改技能名称：输出 "||ACTION:RENAME|新名称"
2. 返回命名阶段：输出 "||ACTION:BACK_TO_NAMING"
3. 直接进入录制：输出 "||ACTION:START_RECORDING"
4. 查看当前状态：输出普通回复
5. 回答用户问题：输出普通回复

输出格式：需要执行动作时，在回复末尾加上 ||ACTION:XXX；否则直接输出回复文本。"""
        response = self._call_llm(prompt)

        if "||ACTION:RENAME|" in response:
            new_name = response.split("||ACTION:RENAME|")[1].split("\n")[0].strip()
            self._rename_skill(new_name)
            return response.replace(f"||ACTION:RENAME|{new_name}", "").strip()
        if "||ACTION:BACK_TO_NAMING" in response:
            self.state = "naming"
            return "已返回命名阶段。请重新输入技能名称。"
        if "||ACTION:START_RECORDING" in response:
            self.state = "recording"
            return "好的，开始进入录制阶段。现在请描述第一步的操作。"
        return response

    def _rename_skill(self, new_name: str):
        old_folder = self.skill_folder
        self.skill_name = new_name
        safe_name = self._safe_filename(new_name)
        new_folder = os.path.join(self.skills_root, safe_name)
        if os.path.exists(old_folder) and old_folder != new_folder:
            shutil.move(old_folder, new_folder)
        self.skill_folder = new_folder
        self._save_skill_file()

    def _auto_read_docs(self, readonly_mode=False) -> str:
        self.readonly_mode = readonly_mode
        docs = [f for f in os.listdir(self.docs_folder) if f.lower().endswith(('.txt', '.doc', '.docx', '.md', '.pdf'))]


        if not docs:
            return f"文档阅读区没有找到文档。请将文档放入 {self.docs_folder} 后重试。"

        full_content = ""
        for doc in docs[:3]:
            path = os.path.join(self.docs_folder, doc)
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    content = f.read()
                full_content += f"\n\n【文档：{doc}】\n{content[:8000]}"
            except:
                pass

        prompt = f"""
请分析以下文档内容，自动生成一个战术技能包。

文档内容：
{full_content[:15000]}

输出 JSON 格式，所有字段根据文档内容自动推断：

{{
    "skill_name": "根据文档主题生成的技能名称（2-8个字）",
    "description": "技能用途的一句话描述",
    "trigger_keywords": ["推断可能触发该技能的关键词"],
    "knowledge_data": {{
        "结构化知识1": "从文档中提取的核心数据",
        "结构化知识2": "规则、价格、流程等"
    }},
    "tactics": [
        "行为准则1：从文档中提取的操作规范",
        "行为准则2：需要遵循的业务规则"
    ]
}}

要求：
1. knowledge_data 把文档中的核心数据结构化保存
2. tactics 把文档中的行为准则、操作规范提取出来
3. 如果文档没有明确某种字段，根据语义推断
4. skill_name 要简洁，2-8个字
5. 不要包含 app_bindings 字段（应用绑定由用户选择）

只输出 JSON，不要输出其他内容。
"""
        try:
            result = self._call_llm(prompt)
            result = result.strip()
            if result.startswith("```json"):
                result = result[7:]
            if result.startswith("```"):
                result = result[3:]
            if result.endswith("```"):
                result = result[:-3]
            result = result.strip()
            
            skill_data = json.loads(result)
            
            # 确保必要字段存在
            if "trigger_keywords" not in skill_data:
                skill_data["trigger_keywords"] = []
            if "knowledge_data" not in skill_data:
                skill_data["knowledge_data"] = {}
            if "tactics" not in skill_data:
                skill_data["tactics"] = []
            
            # 暂存技能数据，等待用户选择应用
            self.pending_skill_data = skill_data
            self.pending_app_selection = True


            trigger_keywords = skill_data.get("trigger_keywords", [])
            
            return f"""✅ 已从 {len(docs)} 个文档中生成技能内容！

技能名称：{skill_data.get('skill_name')}
触发关键词：{', '.join(trigger_keywords) if trigger_keywords else '自动识别'}
知识数据：{len(skill_data.get('knowledge_data', {}))} 项
战术规则：{len(skill_data.get('tactics', []))} 条

📌 **请选择在哪些应用使用这个技能？**

回复示例：
- “微信” （单个应用）
- “微信，飞书，钉钉” （多个应用）
- “全部” （所有应用）
- “跳过” （暂不绑定，后续可修改）

请回复："""
        except Exception as e:
            return f"文档处理失败：{e}\n请尝试“引导我建立”或“跳过”。"

    def _handle_app_selection(self, user_input: str) -> str:
        """处理用户选择应用"""
        if user_input == "跳过":
            app_bindings = []
        elif user_input == "全部":
            app_bindings = ["*"]
        else:
            app_bindings = [app.strip() for app in user_input.split(",")]
        
        # 完善技能数据
        skill_data = self.pending_skill_data
        skill_data["app_bindings"] = app_bindings
        skill_data["source"] = "document" if skill_data.get("source") != "llm_dialog" else "llm_dialog"
        
        # 保存技能到 src/skills/ 目录
        skill_dir = os.path.join(os.path.dirname(__file__), '../skills')
        os.makedirs(skill_dir, exist_ok=True)
        safe_name = self._safe_filename(skill_data.get("skill_name", "auto_skill"))
        skill_file = os.path.join(skill_dir, f"{safe_name}.json")
        with open(skill_file, 'w', encoding='utf-8') as f:
            json.dump(skill_data, f, ensure_ascii=False, indent=2)
        




        # 清理临时数据
        self.pending_skill_data = None
        self.pending_app_selection = False
        
        # 根据模式决定下一步
        if getattr(self, 'readonly_mode', False):
            # 只读模式：直接结束，不进入录制
            self.is_finished = True
            return f"""✅ 技能已保存！

技能名称：{skill_data.get('skill_name')}
应用绑定：{app_bindings if app_bindings else '未绑定（需手动触发）'}
触发关键词：{', '.join(skill_data.get('trigger_keywords', []))}
战术规则：{len(skill_data.get('tactics', []))} 条
知识数据：{len(skill_data.get('knowledge_data', {}))} 项

技能文件：{skill_file}

技能创建完成！可以直接使用。"""
        else:
            # 正常模式：进入录制
            self.state = "recording"
            return f"""✅ 技能已保存！

技能名称：{skill_data.get('skill_name')}
应用绑定：{app_bindings if app_bindings else '未绑定（需手动触发）'}

技能文件：{skill_file}

现在进入录制阶段。请描述第一步操作。"""




    def _start_dialog_building(self) -> str:
        self.dialog_context = []
        return self._continue_dialog_building("")

    def _continue_dialog_building(self, user_input: str) -> str:
        context = "\n".join(self.dialog_context[-10:])
        prompt = f"""你是技能知识收集助手。用户正在创建技能「{self.skill_name}」。
你需要通过对话收集技能的核心知识：
- 技能的核心任务是什么？
- 有哪些必须遵循的业务规则？
- 有哪些特殊注意事项？

当前已收集：
{context}

用户最新回答：{user_input if user_input else "（开始）"}

请决定：
- 信息不够 → 输出一个引导性问题
- 信息足够 → 输出 "!!FINISH!!" 并附上以下 JSON：
{{
    "description": "技能用途的一句话描述",
    "trigger_keywords": ["触发关键词1", "触发关键词2"],
    "knowledge_data": {{
        "requirements": "核心任务要求",
        "special_notes": "特殊注意事项",
        "knowledge_summary": "关键知识点摘要"
    }},
    "tactics": [
        "行为准则1",
        "行为准则2"
    ]
}}

只输出 JSON 或引导问题。"""
        response = self._call_llm(prompt)
        
        if "!!FINISH!!" in response:
            try:
                json_str = response.split("!!FINISH!!")[-1].strip()
                data = json.loads(json_str)
                
                # 构建技能数据
                skill_data = {
                    "skill_name": self.skill_name,
                    "description": data.get("description", ""),
                    "trigger_keywords": data.get("trigger_keywords", []),
                    "knowledge_data": data.get("knowledge_data", {}),
                    "tactics": data.get("tactics", []),
                    "source": "llm_dialog"
                }
                
                # 暂存技能数据，等待用户选择应用
                self.pending_skill_data = skill_data
                self.pending_app_selection = True
                
                trigger_keywords = skill_data.get("trigger_keywords", [])
                
                return f"""✅ 已根据对话生成技能内容！

技能名称：{skill_data.get('skill_name')}
触发关键词：{', '.join(trigger_keywords) if trigger_keywords else '自动识别'}
知识数据：{len(skill_data.get('knowledge_data', {}))} 项
战术规则：{len(skill_data.get('tactics', []))} 条

📌 **请选择在哪些应用使用这个技能？**

回复示例：
- “微信” （单个应用）
- “微信，飞书，钉钉” （多个应用）
- “全部” （所有应用）
- “跳过” （暂不绑定，后续可修改）

请回复："""
            except Exception as e:
                return f'对话处理失败：{e}\n请回复"跳过"直接录制。'
        else:
            self.dialog_context.append(f"用户：{user_input}" if user_input else "")
            self.dialog_context.append(f"助手：{response}")
            return response

    # ==================== 录制阶段 ====================
    def _handle_recording_state(self, user_input: str) -> str:
        if not self.recording_mode:
            self.recording_mode = True
            self.current_step_order = len(self.workflow) + 1
            if user_input:
                return self._handle_recording_step(user_input)
            else:
                return "现在开始录制操作流程。请描述第一步操作（我会实际执行并让你确认）。"
        return self._handle_recording_step(user_input)

    def _handle_recording_step(self, user_input: str) -> str:
        # 回退命令
        if any(kw in user_input for kw in ["退回到第", "回退到第", "返回到第"]):
            match = re.search(r'第(\d+|一|二|三|四|五|六|七|八|九|十)步', user_input)
            if match:
                step_str = match.group(1)
                if step_str.isdigit():
                    step_num = int(step_str)
                else:
                    chinese_num = {"一":1,"二":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9,"十":10}
                    step_num = chinese_num.get(step_str, 1)
                return self._rollback_to_step(step_num)

        # 删除最后N步
        if "删除最后" in user_input and "步" in user_input:
            match = re.search(r'最后(\d+)步', user_input)
            if match:
                return self._delete_last_steps(int(match.group(1)))

        # 修改步骤命令
        modify_match = re.search(r'修改第(\d+)步为?[:：]?\s*(.+)', user_input)
        if modify_match:
            step_num = int(modify_match.group(1))
            new_desc = modify_match.group(2).strip()
            return self._modify_step(step_num, new_desc)

        # 快速确认命令（支持前缀）
        if any(user_input.lower().startswith(kw) for kw in ["正确", "是", "对", "yes", "ok"]):
            return self._handle_confirmation(user_input)
        if any(user_input.lower().startswith(kw) for kw in ["重做", "重来", "不对", "错误", "no"]):
            return self._handle_confirmation("重做")
        if user_input.lower().startswith("跳过"):
            return self._handle_confirmation("跳过")

        if user_input.lower() in ["结束录制", "结束演示", "录制完成"]:
            self.recording_mode = False
            if len(self.workflow) == 0:
                return "未录制任何步骤。回复“继续录制”重新开始，或“结束创建技能”退出。"
            return self._start_review()

        # LLM 分析用户输入（区分操作/聊天/循环/条件）
        analysis = self._analyze_user_intent(user_input)
        action_type = analysis.get("action_type", "execute")

        if action_type == "chat":
            return analysis.get("reply", "请继续描述操作。")
        if action_type == "need_loop":
            self.pending_suggestion = {"type": "loop", "description": analysis.get("description", "")}
            return f"""🔁 检测到您需要重复执行操作：{analysis.get('description', '')}
是否使用【循环】功能？（回复“是”或“否”）"""
        if action_type == "need_if":
            self.pending_suggestion = {"type": "if", "description": analysis.get("description", "")}
            return f"""🔀 检测到需要条件判断：{analysis.get('description', '')}
是否使用【IF】功能？"""
        if action_type == "modify":
            return "请说“修改第X步为...”"

        # 处理 pending suggestion 的反馈
        if self.pending_suggestion and user_input.lower() in ["是", "yes", "ok", "接受", "好"]:
            return self._handle_suggestion_accept()
        if self.pending_suggestion and user_input.lower() in ["否", "no", "拒绝", "不要"]:
            self.pending_suggestion = None
            return "好的，继续普通录制。请描述下一步操作。"

        # 否则当作普通操作指令执行
        return self._execute_and_record(user_input, analysis)

    def _analyze_user_intent(self, user_input: str) -> dict:
        prompt = f"""你是技能录制助手。判断用户输入是【操作指令】还是【聊天/需求】。

【已录制步骤】：{json.dumps(self.workflow[-3:], ensure_ascii=False)}

【用户输入】：{user_input}

输出 JSON：
{{
    "action_type": "execute | need_loop | need_if | modify | chat",
    "description": "简短描述",
    "reply": "如果是chat时的回复"
}}

规则：
- 用户输入是操作电脑的指令（点击、打开、输入、发送、双击、滚动、等待等） → action_type = "execute"
- 用户输入包含“所有”、“每个”、“一直”、“重复”、“循环” → action_type = "need_loop"
- 用户输入包含“如果”、“当...时” → action_type = "need_if"
- 用户输入包含“修改第X步” → action_type = "modify"
- 用户输入是问候、疑问、闲聊 → action_type = "chat"

【重要】当 action_type = "execute" 时，不要提取或修改用户输入。用户输入会原样传给执行模块。

只输出 JSON。"""
        result = self._call_llm(prompt)
        try:
            return json.loads(result)
        except:
            return {"action_type": "execute", "description": user_input}

    def _handle_suggestion_accept(self) -> str:
        sug = self.pending_suggestion
        if not sug:
            return "请先描述需要循环或条件判断的内容。"
        if sug["type"] == "loop":
            self.pending_suggestion = None
            return "请描述循环条件，例如：“直到没有未读消息”、“重复5次”、“对每个联系人”。"
        elif sug["type"] == "if":
            self.pending_suggestion = None
            return "请描述条件判断逻辑，例如：“如果消息包含价格，则回复报价”。"
        return "未知建议类型。"





    def _execute_and_record(self, user_input: str, analysis: dict) -> str:
        """执行操作并记录步骤（记录 example 范例）"""
        exec_desc = user_input
        if analysis.get("action"):
            action = analysis.get("action")
            target = analysis.get("target", "")
            text = analysis.get("input_text", "")
            if action == "TYPE":
                exec_desc = f"{action} {target} 输入{text}"
            else:
                exec_desc = f"{action} {target}"

        print(f"  🎬 [录制执行] {exec_desc}")
        def dummy_reply(msg_id, txt): pass

        try:
            result = self.brain.execute_task(exec_desc, None, dummy_reply, mode="short")
            if result and result.get("success"):
                target_semantic = result.get("target_semantic")
                target_id = result.get("target_id")
                action = result.get("action")
                input_text = result.get("text_input", "")
                
                # 获取节点的完整信息（用于范例）
                target_node = None
                flat_nodes = result.get("flat_nodes", [])
                for node in flat_nodes:
                    if node.get("id") == target_id:
                        target_node = node
                        break
                
                # 构建 example 范例
                example = None
                if target_semantic and target_semantic.get("value"):
                    example = {
                        "method": action,
                        "target": {
                            "id": target_id,
                            "text": target_semantic.get("value"),
                            "type": target_semantic.get("type", "text")
                        },
                        "input": input_text if input_text else ""
                    }
                
                step = {
                    "order": self.current_step_order,
                    "description": user_input,
                    "example": example,
                    "timestamp": time.time()
                }
                
                self.workflow.append(step)
                self.current_step_order += 1
                self.pending_confirmation = step
                
                if not example:
                    return f"""⚠️ 第{step['order']}步执行了，但没有识别到具体目标。
动作：{action}
描述：{user_input}
请重新描述，例如：“点击搜索框”、“点击发送按钮”"""
                
                return f"✅ 第{step['order']}步执行成功！\n动作：{action}\n目标：{target_semantic.get('value')}\n描述：{user_input}\n\n这一步正确吗？请回复“正确”或“重做”。"
            else:
                error = result.get("error", "未知错误")
                return f"❌ 执行失败：{error}\n请重新描述这一步。"
        except Exception as e:
            return f"❌ 执行异常：{e}\n请重试。"



    def _rollback_to_step(self, target_step: int) -> str:
        if target_step < 1 or target_step > len(self.workflow):
            return f"步骤范围错误：当前共有 {len(self.workflow)} 步，请指定 1-{len(self.workflow)} 之间的步骤。"
        removed = self.workflow[target_step:]
        self.workflow = self.workflow[:target_step]
        self.current_step_order = target_step + 1
        self.pending_confirmation = None
        steps_desc = "\n".join([f"第{s['order']}步: {s['description']}" for s in removed])
        return f"""🔄 已回退到第{target_step}步「{self.workflow[-1]['description'] if self.workflow else '开始'}」
删除了以下 {len(removed)} 个步骤：
{steps_desc if steps_desc else '无'}
请从第{target_step + 1}步继续录制。"""

    def _delete_last_steps(self, n: int) -> str:
        if n <= 0 or n > len(self.workflow):
            return f"无法删除{n}步，当前共有{len(self.workflow)}步。"
        self.workflow = self.workflow[:-n]
        self.current_step_order = len(self.workflow) + 1
        self.pending_confirmation = None
        return f"已删除最后{n}步。请继续录制。"

    def _modify_step(self, step_num: int, new_desc: str) -> str:
        if step_num < 1 or step_num > len(self.workflow):
            return f"步骤 {step_num} 不存在，当前共有 {len(self.workflow)} 步。"
        old_desc = self.workflow[step_num-1]["description"]
        self.workflow[step_num-1]["description"] = new_desc
        self.workflow[step_num-1]["example"] = None
        return f"已修改第{step_num}步：\n原「{old_desc}」\n新「{new_desc}」\n请继续录制。"

    def _handle_confirmation(self, resp: str) -> str:
        if resp.lower() in ["正确", "是", "对", "yes", "ok"]:
            self.pending_confirmation = None
            return f"👍 第{self.current_step_order-1}步已确认。\n请描述下一步操作（或输入“结束录制”）。"
        elif resp.lower() in ["重做", "重来", "不对", "错误", "no"]:
            if self.workflow:
                removed = self.workflow.pop()
                self.current_step_order -= 1
                self.pending_confirmation = None
                return f"🔄 已删除第{removed['order']}步。请重新描述这一步："
        elif resp.lower() == "跳过":
            self.pending_confirmation = None
            return f"⏭️ 已跳过第{self.current_step_order-1}步。请描述下一步。"
        return "请回复“正确”/“重做”/“跳过”。"

    # ==================== 复盘阶段 ====================
    def _start_review(self) -> str:
        self.state = "reviewing"
        steps_str = "\n".join([f"{s['order']}. {s['description']}" for s in self.workflow])
        return f"""📋 **录制完成，共 {len(self.workflow)} 个步骤**：

{steps_str}

请选择：
1️⃣ 修改某一步（回复“修改第X步”）
2️⃣ 添加循环/条件（回复“循环”或“条件”）
3️⃣ 回退到某一步（回复“回退到第X步”）
4️⃣ 确认并生成技能（回复“生成技能”）
5️⃣ 放弃并退出（回复“结束创建技能”）
"""

    def _handle_review(self, user_input: str) -> str:
        if user_input == "生成技能":
            return self._finalize_skill()
        if user_input.startswith("修改第"):
            match = re.search(r'第(\d+)步', user_input)
            if match:
                step_num = int(match.group(1))
                return f"请描述第{step_num}步的新内容（我会覆盖原步骤）。"
            return "格式：修改第X步"
        if user_input == "循环":
            return "请描述循环条件，例如：“循环处理所有未读消息，直到没有未读”。"
        if user_input == "条件":
            return "请描述条件判断逻辑，例如：“如果消息包含价格，则回复报价”。"
        if "回退到第" in user_input:
            match = re.search(r'第(\d+)步', user_input)
            if match:
                return self._rollback_to_step(int(match.group(1)))
        modify_match = re.search(r'修改第(\d+)步为?[:：]?\s*(.+)', user_input)
        if modify_match:
            step_num = int(modify_match.group(1))
            new_desc = modify_match.group(2).strip()
            return self._modify_step(step_num, new_desc)
        if user_input.startswith("删除最后"):
            match = re.search(r'最后(\d+)步', user_input)
            if match:
                return self._delete_last_steps(int(match.group(1)))
        return "请回复“生成技能”、“修改第X步”、“循环”、“条件”、“回退到第X步”或“结束创建技能”。"

    def _finalize_skill(self) -> str:
        skill_file = os.path.join(self.skill_folder, f"{self._safe_filename(self.skill_name)}.json")
        skill_data = {
            "skill_name": self.skill_name,
            "created": time.time(),
            "steps": self.workflow,   
            "version": "1.0"
        }
        with open(skill_file, 'w', encoding='utf-8') as f:
            json.dump(skill_data, f, ensure_ascii=False, indent=2)
        self.is_finished = True
        return f"""🎉 **技能创建完成！**
技能名称：{self.skill_name}
存储位置：{skill_file}
步骤数：{len(self.workflow)}

使用方法：在聊天中说“执行技能 {self.skill_name}”即可运行。
"""

    def _start_recording_mode(self):
        self.recording_mode = True
        self.current_step_order = len(self.workflow) + 1
        self.state = "recording_workflow"

    def _force_exit(self) -> str:
        self.is_finished = True
        return "技能创建已取消。"

    def _save_skill_file(self):
        init_file = os.path.join(self.skill_folder, f"{self._safe_filename(self.skill_name)}.json")
        with open(init_file, 'w', encoding='utf-8') as f:
            json.dump({"skill_name": self.skill_name, "created": time.time(), "steps": []}, f, ensure_ascii=False)

    def _safe_filename(self, name: str) -> str:
        invalid = '<>:"/\\|?*'
        for ch in invalid:
            name = name.replace(ch, '_')
        return name[:50]

    def _call_llm(self, prompt: str) -> str:
        import requests
        headers = {"Authorization": f"Bearer {self.llm_api_key}", "Content-Type": "application/json"}
        payload = {"model": self.llm_model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.3}
        try:
            resp = requests.post(self.llm_api_url, headers=headers, json=payload, timeout=120)
            return resp.json()['choices'][0]['message']['content'].strip()
        except Exception as e:
            return f"调用LLM失败：{e}"