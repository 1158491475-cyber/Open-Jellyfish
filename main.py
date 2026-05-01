# main.py
import sys
import os
import json
import threading
import traceback
import time
from datetime import datetime

# ==========================================
# 📝 全自动日志记录系统 (重定向 stdout/stderr)
# ==========================================
class Logger(object):
    def __init__(self, filename="log.txt"):
        self.terminal = sys.stdout
        log_dir = os.path.dirname(filename)
        if log_dir and not os.path.exists(log_dir):
            os.makedirs(log_dir)
        self.log = open(filename, "a", encoding="utf-8")

    def write(self, message):
        self.terminal.write(message)
        self.log.write(message)
        self.log.flush()

    def flush(self):
        self.terminal.flush()
        self.log.flush()

# 初始化日志
log_folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
log_filename = os.path.join(log_folder, f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt")
sys.stdout = Logger(log_filename)
sys.stderr = sys.stdout

# 强制将项目根目录加入环境路径
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

try:
    import uiautomation as auto
    from src.core.brain import OmniBrain

    print(f"📄 日志已同步开启：{log_filename}")
    print("🦾 正在加载全地形特工系统...")
    
    # 初始化大脑
    brain = OmniBrain()
    
    # 线程锁
    execution_lock = threading.Lock()

    # 本地回复函数
    def local_reply(message_id, text):
        """本地命令行回复"""
        print(f"\n🤖 [系统回复] {text}\n")

    # 飞书回复函数
    def feishu_reply(message_id, text):
        """飞书回复"""
        try:
            import lark_oapi as lark
            import lark_oapi.api.im.v1 as lark_im
            import config
            content = json.dumps({"text": text})
            client = lark.Client.builder().app_id(config.FEISHU_APP_ID).app_secret(config.FEISHU_APP_SECRET).build()
            request = lark_im.ReplyMessageRequest.builder() \
                .message_id(message_id) \
                .request_body(lark_im.ReplyMessageRequestBody.builder()
                              .content(content)
                              .msg_type("text")
                              .build()) \
                .build()
            client.im.v1.message.reply(request)
        except Exception as e:
            print(f"❌ 回复飞书失败: {e}")

    def execute_with_lock(user_text, message_id, reply_func):
        """带锁的线程执行"""
        if not execution_lock.acquire(blocking=False):
            reply_func(message_id, "⚠️ 报告指挥官，当前有任务正在执行中，请稍后...")
            return

        with auto.UIAutomationInitializerInThread(debug=False):
            try:
                brain.process_message(user_text, message_id, reply_func)
            except Exception as e:
                error_info = traceback.format_exc()
                print(f"❌ 执行异常:\n{error_info}")
                reply_func(message_id, f"❌ 抱歉指挥官，发生错误：{str(e)}")
            finally:
                execution_lock.release()

    # ==========================================
    # 飞书机器人模式（后台线程）
    # ==========================================
    def run_feishu_mode():
        import lark_oapi as lark
        import config
        
        def on_feishu_message(data):
            try:
                message = data.event.message
                if message.message_type != "text":
                    return
                content = json.loads(message.content)
                user_text = content.get("text", "").strip()
                message_id = message.message_id
                print(f"📩 收到飞书指令: {user_text}")
                t = threading.Thread(target=execute_with_lock, args=(user_text, message_id, feishu_reply))
                t.daemon = True
                t.start()
            except Exception as e:
                print(f"❌ 飞书消息处理失败: {e}")

        event_handler = lark.EventDispatcherHandler.builder("", "") \
            .register_p2_im_message_receive_v1(on_feishu_message) \
            .build()
            
        ws_client = lark.ws.Client(
            config.FEISHU_APP_ID,
            config.FEISHU_APP_SECRET,
            event_handler=event_handler,
            log_level=lark.LogLevel.ERROR
        )
        ws_client.start()
        
        while True:
            time.sleep(1)

    # ==========================================
    # 本地命令行模式（主线程）
    # ==========================================
    def run_local_mode():
        print("本地模式已启动，输入指令...")
        
        message_counter = 0
        
        while True:
            try:
                user_input = input("✒️ 你: ").strip()
                if user_input.lower() in ['exit', 'quit', '退出']:
                    print("👋 再见！")
                    break
                if not user_input:
                    continue
                
                message_counter += 1
                message_id = f"local_{message_counter}"
                print(f"\n📤 [发送] {user_input}")
                
                t = threading.Thread(target=execute_with_lock, args=(user_input, message_id, local_reply))
                t.daemon = True
                t.start()
                t.join()
                
            except KeyboardInterrupt:
                print("\n👋 再见！")
                break
            except Exception as e:
                print(f"❌ 错误: {e}")

    # ==========================================
    # 主入口：双模式同时运行
    # ==========================================
    if __name__ == "__main__":
        print("\n" + "="*50)
        print("🌐 [总司令部] Openjellyfish 已启动！")
        print(f"📁 本次会话日志: {log_filename}")
        print("🚀 天地线已贯通，等待指挥官指令...")
        print("="*50 + "\n")
        
        # 启动飞书后台线程
        feishu_thread = threading.Thread(target=run_feishu_mode, daemon=True)
        feishu_thread.start()
        print("📡 [飞书] 机器人模式已启动（后台运行）")
        
        # 本地模式在主线程运行
        run_local_mode()

except Exception as e:
    print("\n" + "💥"*20)
    print("❌ 致命错误：程序启动失败！")
    traceback.print_exc()
    input("\n⌨️ 按【回车键】退出...")