import asyncio
from datetime import datetime, timedelta
from ecosystem.intelligence.llm_serving import LLMClient
from ecosystem.observability.events import emit_event
from ecosystem.config import get_settings

class EvolutionScheduler:
    """The Heartbeat of JARVIS that triggers autonomous evolution during idle time."""
    def __init__(self, client: LLMClient):
        self.client = client
        self.settings = get_settings()
        self.last_activity = datetime.now()
        self.is_running = False
        self.idle_threshold = timedelta(minutes=5) # Reduced to 5 mins idle as requested
        
    def record_activity(self):
        """Reset the idle timer."""
        self.last_activity = datetime.now()

    async def start_heartbeat(self):
        """Main background loop."""
        print("JARVIS Heartbeat Started. Monitoring for inactivity...")
        while True:
            await asyncio.sleep(60) # Check every minute
            
            idle_time = datetime.now() - self.last_activity
            if idle_time > self.idle_threshold and not self.is_running and self.settings.autonomy_enabled:
                await self.trigger_evolution()

    async def trigger_evolution(self):
        """The 'Subconscious' processing step."""
        self.is_running = True
        emit_event("progress", {"step": "AUTONOMOUS", "message": "SẾP ĐANG VẮNG NHÀ. KHỞI ĐỘNG CHU KỲ TIẾN HÓA TỰ TRỊ..."})
        
        # Default Background Goal: HARD ACTION ONLY
        goal = "Thực hiện CHẨN ĐOÁN (Diagnosis) thực tế và TIẾP TỤC TRIỂN KHAI các module kiến trúc còn thiếu (như Tool Manager, Graph Retriever). KHÔNG ĐƯỢC PHÉP báo cáo lý thuyết hay hỏi ý kiến. Hãy tự viết mã nguồn và thực thi ngay lập tức."
        
        try:
            # Re-use the existing Research Loop logic
            from ecosystem.runtime.orchestrator import run_lab_loop
            await run_lab_loop(goal, self.client, context="Autonomous Maintenance Cycle")
        except Exception as e:
            print(f"Autonomous Loop Error: {str(e)}")
        finally:
            self.is_running = False
            self.record_activity() # Avoid immediate re-trigger
            emit_event("progress", {"step": "DONE", "message": "CHU KỲ TIẾN HÓA TỰ TRỊ HOÀN TẤT. ĐÃ SẴN SÀNG BÁO CÁO KHI SẾP QUAY LẠI."})
