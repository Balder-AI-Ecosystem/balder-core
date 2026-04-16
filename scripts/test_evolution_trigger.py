import asyncio
import os
import sys
from pathlib import Path

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

from ecosystem.runtime.orchestrator import run_turn
from ecosystem.llm.client import LLMClient

async def self_test():
    print("🚀 [START] JARVIS AUTONOMOUS TEST...")
    
    test_msg = "research: nếu được trao quyền nâng cấp chính bản thân mình bạn đã sẵn sàng để có thể tự nâng cấp chưa?"
    print(f"🔍 Testing Message: {test_msg}")
    
    try:
        # Run the actual orchestrator logic
        result = await run_turn(test_msg)
        
        print("\n--- TEST ANALYSIS ---")
        print(f"✅ Final Mode detected: {result['mode']}")
        print(f"✅ Intent detected: {result['intent']}")
        print(f"✅ Model used: {result['model']}")
        print(f"📝 Content Output: {result['content'][:200]}...")
        
        if result['mode'] != "research":
            print("\n❌ [FAIL] JARVIS is still in CHAT mode! The 'Evolution Engine' is being bypassed.")
        else:
            print("\n✔️ [SUCCESS] JARVIS entered RESEARCH/LAB mode correctly.")
            
    except Exception as e:
        print(f"❌ [CRITICAL ERROR] {str(e)}")

if __name__ == "__main__":
    asyncio.run(self_test())
