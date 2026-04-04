# Persona Hub (Tencent AI Lab)

> [!IMPORTANT]
> **Trạng thái:** Tri thức cốt lõi (Core Research).  
> **Ứng dụng:** Synthetic Data Generation, Multi-Agent Persona Injection, Fine-tuning.

## 1. Tổng quan
**Persona Hub** là một kho dữ liệu khổng lồ chứa hơn **1 tỷ "persona"** (nhân vật/thân phận) khác nhau, được thiết kế bởi **Tencent AI Lab** để giải quyết vấn đề thiếu hụt dữ liệu chất lượng cao trong việc huấn luyện các mô hình ngôn ngữ lớn (LLM).

- **Tên chính thức:** Persona Hub
- **Tác giả:** Tencent AI Lab
- **Mục tiêu:** Sử dụng các "thân phận" này để tạo ra dữ liệu tổng hợp (synthetic data) có độ đa dạng và chuyên môn cao.

## 2. Các thành phần dữ liệu (Datasets)
Tencent đã công bố các tập dữ liệu mẫu quan trọng trên GitHub và Hugging Face:

| Loại dữ liệu | Quy mô | Mô tả |
| :--- | :--- | :--- |
| **Toán học** | 50.000 mẫu | Bài toán được tạo ra bởi các persona chuyên gia toán học. |
| **Logic** | 50.000 mẫu | Kiểm tra khả năng suy luận phức tạp. |
| **Tri thức chuyên sâu** | 10.000 mẫu | Văn bản chuyên môn về nhiều lĩnh vực. |
| **Hội thoại Game (NPC)** | 10.000 mẫu | Kịch bản hội thoại đa nhân vật. |
| **Công cụ (Tools/Functions)** | 5.000 mẫu | API và hướng dẫn sử dụng công cụ cho AI Agent. |

## 3. Tầm quan trọng chiến lược
Thông thường, AI được huấn luyện trên dữ liệu web chung chung. Persona Hub cho phép tạo ra dữ liệu từ **góc nhìn của 1 tỷ người khác nhau**:
- **Ví dụ:** Thay vì chỉ yêu cầu AI "viết mã Python", Persona Hub giả lập một "Kỹ sư phần mềm 20 năm kinh nghiệm tại Google" để tạo ra nội dung có chiều sâu và độ chuẩn xác kỹ thuật cao hơn.

## 4. Tài nguyên (Sources)
- **GitHub:** [tencent-ailab/persona-hub](https://github.com/tencent-ailab/persona-hub)
- **Hugging Face:** [Tencent/Persona-Hub](https://huggingface.co/datasets/Tencent/Persona-Hub)

---
*Cập nhật bởi: Jarvis J3.5*  
*Vị trí lưu trữ: /external_brain/core_knowledge/computer_science/ai_research/datasets/*
