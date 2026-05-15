from typing import Dict, Any, List
from ecosystem.intelligence.llm_serving import get_model_roles

class NewsAgent:
    """The NewsAgent (SEAF specialized) for summarizing and verifying AI news."""
    
    def __init__(self, client):
        self.client = client
        self.roles = get_model_roles()

    async def batch_summarize(self, raw_news: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        # Using E2B (fast) for summarization
        # ...
        return []

    async def summarize_paper(self, paper: Dict[str, Any]) -> Dict[str, Any]:
        """Summarize a single paper using E2B (fast)."""
        prompt = f"Tóm tắt ngắn gọn Paper sau: {paper['title']}\nAbstract: {paper['summary']}"
        system_prompt = "You are a research assistant. Summarize the paper in 3 bullet points in Vietnamese. Be technical and concise."
        
        summary_text = await self.client.generate(
            prompt,
            model=self.roles["fast"],
            system_prompt=system_prompt,
            keep_alive=0
        )
        paper["ai_summary"] = summary_text
        return paper

    async def verify_insight(self, summary: Dict[str, Any]) -> Dict[str, Any]:
        """Deep verification to filter 'nonsense' (noise, trivial updates, fake hype)."""
        prompt = f"Kiểm chứng Paper sau: {summary['title']}\nTóm tắt: {summary['ai_summary']}"
        system_prompt = (
            "You are a critical AI senior researcher. Your goal is to DISCARD 'nonsense' news.\n"
            "Nonsense includes: pure hype without code, trivial tweaks to existing models, "
            "vague corporate updates, OR low-impact academic noise.\n"
            "Return JSON: {\"status\": \"VERIFIED|TRASH\", \"score\": 1-5, \"reason\": \"Vietnamese reasoning\"}"
        )
        
        decision_raw = await self.client.generate(
            prompt,
            model=self.roles["reasoning"],
            system_prompt=system_prompt,
            json_format=True,
            keep_alive=0
        )
        return self.client.parse_json(decision_raw)

    async def run_news_pulse(self, raw_papers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Stream processing: Fetch -> Summarize -> Filter -> Save."""
        verified_news = []
        for paper in raw_papers:
            # 1. Quick Summary
            paper = await self.summarize_paper(paper)
            
            # 2. Critical Filtering (Phần Sếp yêu cầu loại tin vớ vẩn)
            decision = await self.verify_insight(paper)
            
            if decision["status"] == "VERIFIED" and decision["score"] >= 3:
                paper["verification"] = decision
                verified_news.append(paper)
            else:
                # Log the discard reason for observability
                print(f"[TRASH REJECTED] {paper['title']} - Reason: {decision['reason']}")
                
        return verified_news
