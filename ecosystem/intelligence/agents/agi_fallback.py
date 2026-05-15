import asyncio
import logging
from typing import Optional

from ecosystem.config import get_settings
from ecosystem.domains.desktop import ToolActionRequest
from ecosystem.kernel.execution_handoff import build_execution_lab_module
from ecosystem.observability.events import emit_event

logger = logging.getLogger(__name__)

class AGIFallbackMechanism:
    """
    AGI Fallback: Tự động hóa trình duyệt để nhờ ChatGPT (Web) hỗ trợ sửa lỗi, 
    hoặc đình chỉ vòng lặp để xin ý kiến con người (Human-in-the-loop).
    """
    def __init__(self):
        self.settings = get_settings()
        self.execution = build_execution_lab_module(
            state_dir=self.settings.state_dir,
            outputs_dir=self.settings.outputs_dir
        )

    async def ask_chatgpt_via_browser(self, error_message: str, code_context: str) -> Optional[str]:
        emit_event("progress", {
            "step": "CHATGPT_FALLBACK", 
            "message": "Đang khởi động Browser Session để hỏi ChatGPT..."
        })
        
        prompt = (
            "Tôi đang code đoạn này và gặp lỗi, hãy sửa nó giúp tôi. Chỉ trả về code, không giải thích dài dòng.\n"
            f"Lỗi: {error_message[:500]}\n"
            f"Code: {code_context[:2000]}"
        )
        
        try:
            # 1. Điều hướng tới ChatGPT
            await self._run_browser_action("browser_session.observe_page", {"target": "https://chatgpt.com"})
            await asyncio.sleep(3) # Đợi trang load
            
            # 2. Focus vào ô chat của ChatGPT
            await self._run_browser_action("browser_session.click_text", {"target": "Message ChatGPT"})
            await asyncio.sleep(1)
            
            # Gõ nội dung (truyền vào target theo đúng schema)
            await self._run_browser_action("browser_session.type_text", {
                "target": prompt
            })
            await asyncio.sleep(1)
            
            # 3. Bấm nút Gửi
            await self._run_browser_action("browser_session.click_text", {"target": "Send message"})
            
            emit_event("progress", {
                "step": "CHATGPT_FALLBACK", 
                "message": "Đã gửi câu hỏi, đang quét DOM chờ phản hồi..."
            })
            
            # 4. Vòng lặp chờ ChatGPT gõ xong (scan DOM)
            for _ in range(15):
                await asyncio.sleep(2)
                page_state = await self._run_browser_action("browser_session.observe_page", {})
                text_content = page_state.get("visible_text", "")
                
                # Check nếu ChatGPT đã sinh xong (dựa vào cờ UI hoặc độ dài text)
                if "Copy code" in text_content or "```" in text_content:
                    # Trích xuất đoạn code cuối cùng được sinh ra
                    parts = text_content.split("```")
                    if len(parts) >= 3:
                        solution_code = parts[-2]
                        emit_event("progress", {
                            "step": "CHATGPT_FALLBACK", 
                            "message": "Đã lấy được code giải pháp từ ChatGPT!"
                        })
                        return solution_code
            
            emit_event("progress", {
                "step": "CHATGPT_FALLBACK", 
                "message": "Timeout khi chờ ChatGPT trả lời."
            })
            return None
            
        except Exception as e:
            logger.error(f"Lỗi trong quá trình thao tác Browser ChatGPT: {e}")
            return None

    async def ask_human_for_help(self, error_message: str) -> str:
        emit_event("progress", {
            "step": "HUMAN_IN_THE_LOOP", 
            "message": f"Hệ thống bế tắc ở lỗi: {error_message}. Đang chuyển trạng thái chờ hỗ trợ từ Operator."
        })
        
        # Trong thực tế, hệ thống sẽ đẩy 1 notification qua Telegram hoặc luồng UI pending
        # Tạm thời mô phỏng cơ chế chờ input file hoặc pending state
        # TODO: Tích hợp với PendingConfirmation queue của JAVIS
        
        await asyncio.sleep(2)
        # Giả lập Operator gõ phản hồi
        return "Hãy thử sử dụng thư viện asyncio thay vì threading, và thêm tham số timeout."

    async def _run_browser_action(self, action: str, parameters: dict) -> dict:
        req = ToolActionRequest(
            adapter_name="browser_session",
            action=action,
            parameters=parameters,
            confirmed=True
        )
        return await self.execution.execute_tool_action_async(req)
