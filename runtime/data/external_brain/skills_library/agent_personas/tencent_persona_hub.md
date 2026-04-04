# Kỹ Năng: Ứng dụng Persona Hub cho AI_DEV_SYSTEM

> [!IMPORTANT]
> **Ứng dụng:** Multi-Agent Persona Injection, Fine-tuning, Agent Testing.  
> **Cấu hình tối ưu:** 12GB VRAM (GTX 3060).

## 1. Ứng dụng cho Multi-Agent
Vì bạn đang xây dựng hệ thống **AI_DEV_SYSTEM** (multi-agent) và card đồ họa GTX 3060 12GB, Persona Hub có thể giúp ích rất nhiều:

- **Nhập vai (Persona Injection):** Sử dụng các Persona từ bộ dữ liệu này để tạo ra các tập dữ liệu nhỏ chuyên biệt. Giúp AI của bạn thực sự "nhập vai" vào các vị trí như **Code Reviewer**, **Tester**, hay **Architect**.
- **Kiểm thử AI Agent:** Sử dụng 5.000 mẫu "Tools" từ Persona Hub để test khả năng gọi hàm (function calling) của các model nội bộ như DeepSeek hay Llama.

## 2. Chiến lược Tối ưu VRAM (12GB)
Với **12GB VRAM**, bạn không nên nạp toàn bộ 1 tỷ persona. Hãy chọn lọc:
- **Programming & Reasoning:** Ưu tiên các tập JSON liên quan đến lập trình và suy luận logic.
- **Dữ liệu mỏng:** Chỉ nạp các Persona có kiến trúc nhẹ (Dưới 3B tham số nếu là model hoặc file JSON nhỏ gọn).

## 3. Script tải dữ liệu (Quick Command Tips)
Dưới đây là cách nhanh nhất để lấy các file dữ liệu cụ thể từ Hugging Face về máy:

```bash
# Cài đặt thư viện (nếu chưa có)
pip install huggingface_hub

# Tải bộ dữ liệu Tools (5,000 mẫu) - Rất hữu ích cho Agent Function Calling
huggingface-cli download Tencent/Persona-Hub tools.json --repo-type dataset --local-dir ./datasets/persona_hub/
```

> [!TIP]
> **Khuyên dùng:** Sếp nên ưu tiên tải tệp `programming_persona.json` (nếu có trong repo) để tích hợp vào hệ thống Agent Code của mình.

---
*Vị trí lưu trữ: /external_brain/skills_library/agent_personas/*
