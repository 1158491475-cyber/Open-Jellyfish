# src/tools/sys_interpreter.py
import sys
import io
import traceback

class CodeInterpreter:
    """💻 纯数据与系统调度神兵：本地 Python 脚本沙箱"""

    def run(self, code_str: str) -> str:
        """
        接收大模型生成的 Python 代码并执行，捕获其标准输出。
        """
        print("\n⚙️ [数据之剑] 正在后台执行大模型生成的 Python 脚本...")
        
        # 1. 创建一个内存通道，用来拦截代码里的 print 输出
        stdout_capture = io.StringIO()
        original_stdout = sys.stdout
        sys.stdout = stdout_capture

        try:
            # 2. 创建一个纯净的命名空间，防止代码污染我们特工的全局变量
            exec_globals = {}
            
            # 3. 拔剑执行！
            exec(code_str, exec_globals)
            
            # 4. 获取执行期间所有的 print 内容
            output = stdout_capture.getvalue().strip()
            
            if not output:
                return "✅ 脚本执行成功 (无打印输出)。"
            return f"✅ 脚本执行成功。\n输出结果:\n{output}"

        except Exception as e:
            # 5. 如果代码写错了，把完整的报错堆栈抓回来，扔给大模型让它反思修改
            error_trace = traceback.format_exc()
            return f"❌ 脚本执行崩溃 (请反思代码逻辑):\n{error_trace}"
            
        finally:
            # 6. 务必把系统的标准输出通道还回去，否则我们自己的控制台就哑巴了
            sys.stdout = original_stdout